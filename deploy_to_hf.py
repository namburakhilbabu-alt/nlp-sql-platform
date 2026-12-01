"""
Deploy this project to its Hugging Face Space in one command:

    python deploy_to_hf.py

What it does:
  1. Downloads a clean copy of the `main` branch straight from GitHub, so local
     leftovers (venv folders, chroma_db, enterprise.db, edited files) never get uploaded.
  2. Makes the Space an exact copy of it: uploads every file and deletes anything
     on the Space that isn't in the repo.
  3. Waits for the Space to rebuild and checks that it answers.

Needs: pip install -U huggingface_hub
Login: the first run asks for a Hugging Face token with WRITE access
       (huggingface.co -> Settings -> Access Tokens). It is saved for next time.
Options: --space user/name  --branch main  --no-wait
         --check   only compare the Space with GitHub, change nothing
"""
import argparse
import io
import json
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

GITHUB_REPO = "namburakhilbabu-alt/nlp-sql-platform"
DEFAULT_SPACE = "akhilbabunambur/Datamind"


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "deploy-script"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy GitHub main to the Hugging Face Space.")
    parser.add_argument("--space", default=DEFAULT_SPACE, help="Space id, e.g. user/name")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--no-wait", action="store_true", help="don't wait for the rebuild")
    parser.add_argument("--check", action="store_true", help="only compare the Space with GitHub")
    args = parser.parse_args()

    try:
        from huggingface_hub import CommitOperationAdd, HfApi, get_token, login
    except ImportError:
        sys.exit("huggingface_hub is missing. Run:  pip install -U huggingface_hub")

    api = HfApi()
    if not args.check:
        if not get_token():
            print("Paste a Hugging Face token with WRITE access (huggingface.co -> Settings -> Access Tokens):")
            login()
        print(f"Logged in to Hugging Face as: {api.whoami()['name']}")

    commit = json.loads(fetch(f"https://api.github.com/repos/{GITHUB_REPO}/commits/{args.branch}"))
    sha, title = commit["sha"][:7], commit["commit"]["message"].splitlines()[0]
    print(f"GitHub {args.branch} is at {sha}: {title}")

    print("Downloading a clean copy from GitHub...")
    archive = fetch(f"https://codeload.github.com/{GITHUB_REPO}/zip/refs/heads/{args.branch}")
    with tempfile.TemporaryDirectory() as tmp:
        zipfile.ZipFile(io.BytesIO(archive)).extractall(tmp)
        folder = next(Path(tmp).iterdir())  # zip contains a single <repo>-<branch>/ folder
        files = sorted(str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file())
        if args.check:
            return report(api, args.space, folder, files, sha)
        deletions = plan_deletions(api, args.space, files)
        if deletions:
            # Separate commit first: Hugging Face caps a repo at 20,000 files and counts
            # new files before deletions, so a full repo must be cleaned before adding.
            print(f"Removing {len(deletions)} leftover paths from {args.space}: "
                  + ", ".join(op.path_in_repo for op in deletions[:8]))
            api.create_commit(
                repo_id=args.space,
                repo_type="space",
                operations=deletions,
                commit_message="Remove files that are not in GitHub",
            )
        print(f"Uploading {len(files)} files to {args.space}...")
        api.create_commit(
            repo_id=args.space,
            repo_type="space",
            operations=[
                CommitOperationAdd(path_in_repo=name, path_or_fileobj=str(folder / name)) for name in files
            ],
            commit_message=f"Deploy GitHub {args.branch} {sha}: {title}",
        )

    remote = sorted(f for f in api.list_repo_files(args.space, repo_type="space") if f != ".gitattributes")
    if remote != files:
        extra, missing = set(remote) - set(files), set(files) - set(remote)
        sys.exit(f"Space does not match GitHub. Extra: {sorted(extra)[:10]} Missing: {sorted(missing)[:10]}")
    print(f"Space files now match GitHub {sha} exactly ({len(files)} files).")

    host = args.space.replace("/", "-").replace("_", "-").lower()
    url = f"https://{host}.hf.space"
    if args.no_wait:
        print(f"Done. The Space is rebuilding; open {url} in a few minutes.")
        return

    print("Waiting for the Space to rebuild (usually 5-8 minutes)...")
    started = time.time()
    stage, rebuilt = None, False
    while time.time() - started < 20 * 60:
        time.sleep(20)
        new_stage = api.get_space_runtime(args.space).stage
        if new_stage != stage:
            print(f"  status: {new_stage}")
            stage = new_stage
        if stage in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR"):
            sys.exit(f"Build failed. Open https://huggingface.co/spaces/{args.space} -> Logs to see why.")
        # Right after the upload the old container still says RUNNING; wait for the rebuild.
        rebuilt = rebuilt or stage != "RUNNING" or time.time() - started > 180
        if stage == "RUNNING" and rebuilt:
            try:
                health = json.loads(fetch(f"{url}/api/v1/health"))
                print(f"  health: {health.get('status')}, database: {health.get('database')}")
                if health.get("status") == "healthy":
                    print(f"\nDeployed. Open {url}")
                    return
            except Exception:
                pass  # container still starting
    sys.exit(f"Timed out waiting. Check https://huggingface.co/spaces/{args.space} -> Logs.")


def plan_deletions(api, space, files):
    """Delete ops for everything on the Space that isn't in the repo.
    Whole leftover folders (e.g. an uploaded venv) are removed with one op each."""
    from huggingface_hub import CommitOperationDelete

    keep = set(files) | {".gitattributes"}
    kept_dirs = {"/".join(f.split("/")[:i]) for f in keep for i in range(1, f.count("/") + 1)}
    ops, removed_dirs = [], set()
    for name in sorted(api.list_repo_files(space, repo_type="space")):
        if name in keep:
            continue
        parts = name.split("/")
        # the highest parent folder that holds nothing we keep
        top = next(("/".join(parts[:i]) for i in range(1, len(parts)) if "/".join(parts[:i]) not in kept_dirs), None)
        if top:
            if top not in removed_dirs:
                removed_dirs.add(top)
                ops.append(CommitOperationDelete(path_in_repo=top + "/", is_folder=True))
        else:
            ops.append(CommitOperationDelete(path_in_repo=name))
    return ops


def report(api, space, folder, files, sha):
    """Compare the Space with the GitHub copy file by file (content included)."""
    from huggingface_hub import hf_hub_download

    remote = sorted(f for f in api.list_repo_files(space, repo_type="space") if f != ".gitattributes")
    extra = sorted(set(remote) - set(files))
    missing = sorted(set(files) - set(remote))
    changed = []
    for name in sorted(set(files) & set(remote)):
        if name.endswith((".docx", ".png", ".jpg")):
            continue
        local = (folder / name).read_bytes()
        remote_bytes = Path(hf_hub_download(space, name, repo_type="space")).read_bytes()
        if local != remote_bytes:
            changed.append(name)
    print(f"Space {space} vs GitHub {sha}:")
    print(f"  only on Space : {len(extra)} {extra[:8]}")
    print(f"  missing       : {len(missing)} {missing[:8]}")
    print(f"  different     : {len(changed)} {changed[:8]}")
    if extra or missing or changed:
        sys.exit("NOT in sync. Run:  python deploy_to_hf.py")
    print("In sync: the Space runs exactly what is on GitHub.")


if __name__ == "__main__":
    main()
