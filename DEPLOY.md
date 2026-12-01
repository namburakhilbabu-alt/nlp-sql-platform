# Deploy to Hugging Face — quick steps

The live app is the Hugging Face Space **akhilbabunambur/Datamind**.
GitHub `main` is the source of truth; `deploy_to_hf.py` makes the Space an exact copy of it.

## Every time you want to deploy

Open a terminal (PowerShell on Windows) in your project folder and run:

```bash
git fetch origin
git reset --hard origin/main
python -m pip install -U huggingface_hub
python deploy_to_hf.py
```

- **First run only:** it asks for a Hugging Face token. Create one at huggingface.co → Settings → Access Tokens → **New token** → type **Write**, and paste it. It's remembered after that.
- The script downloads a clean copy from GitHub. Local folders like `venv`, `chroma_db` or `enterprise.db` are never uploaded.
- It removes anything on the Space that isn't in GitHub, uploads the code, then waits for the rebuild (5–8 minutes) and checks the app is healthy.
- The last line shows the live URL: https://akhilbabunambur-datamind.hf.space

> Why `reset --hard` instead of `git pull`? The GitHub history was cleaned up once, so an old copy can't pull normally. `reset --hard` makes your folder match GitHub. It discards uncommitted edits to tracked files and leaves untracked folders like `venv_nlp` alone.

## Check that the Space matches GitHub (changes nothing)

```bash
python deploy_to_hf.py --check
```

It prints `In sync` or lists what differs.

## One-time settings on the Space (huggingface.co, in the browser)

Space → **Settings** → **Variables and secrets**:

| Name | Type | Value |
|---|---|---|
| `GROQ_API_KEY` | Secret | your key from console.groq.com (free) |
| `GROQ_MODEL` | Variable (optional) | leave unset for `openai/gpt-oss-20b`. If you set it earlier, make sure it isn't a retired model like `llama-3.1-8b-instant` |

## Making a code change

```bash
# edit files, then:
git add -A
git commit -m "describe the change"
git push origin main
python deploy_to_hf.py
```

## If something goes wrong

| Problem | Fix |
|---|---|
| `git fetch` says "not a git repository" | Clone fresh: `git clone https://github.com/namburakhilbabu-alt/nlp-sql-platform.git`, `cd` into it, then run the steps again |
| `python` not found (Windows) | Use `py` instead of `python` |
| "401" or "not authorized" from Hugging Face | Your token is read-only. Create a **Write** token and run `hf auth login` |
| Script says "Build failed" | Open the Space → **Logs** tab to see the error |
| App answers "language model is unavailable" | Check the `GROQ_API_KEY` secret and the `GROQ_MODEL` variable (see above) |
| Office network: nothing happens for minutes | Hugging Face uploads may be blocked; run it from a home network |
