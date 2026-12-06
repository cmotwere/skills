# Fixes

## A secret was committed

1. **Revoke and replace it at the provider first.** This is the only fix that protects you.
   - GitHub token: Settings > Developer settings > Personal access tokens > delete, then create a new one
   - AWS key: IAM > Users > Security credentials > deactivate and delete the key
   - Azure: Storage account > Security + networking > Access keys > Rotate key; for an Entra ID client
     secret, App registrations > the app > Certificates & secrets > delete it and add a new one; for a
     SAS token, rotate the account key it was signed with (or revoke its stored access policy)
   - Twilio: Console > Account > API keys & tokens (delete API keys; for the auth token, request a
     secondary token and promote it)
   - SendGrid: Settings > API Keys > delete
   - Supabase: Project Settings > API keys. The `anon`/publishable key is meant to be public (protect data
     with Row Level Security); the `service_role`/secret key bypasses it and must be rotated if leaked
   - Slack or Discord webhooks: delete the webhook and create a new one; anyone with the URL can post
   - Google API key: Google Cloud Console > APIs & Services > Credentials > regenerate, and add
     application and API restrictions (Firebase web keys are visible by design; restrictions protect them)
   - Stripe, OpenAI, Anthropic, Groq, Hugging Face, Mailchimp, Mailgun, npm, PyPI, GitLab, Shopify,
     DigitalOcean, Databricks, Telegram: the API keys or tokens page of that service's dashboard
   - Database password: change it on the database server, then update the app's environment
   - Django `SECRET_KEY`: generate a new one, which signs out all users:
     `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`
2. **Read it from the environment instead:**
   ```python
   import os
   API_KEY = os.environ["API_KEY"]
   ```
   Locally, put it in a git-ignored `.env` file (and load it with python-dotenv) or `export API_KEY=...`.
3. Commit the change. The old value stays in history; that's acceptable once it's revoked.

## Remove a file from the repo but keep it on your computer

```bash
git rm --cached .env                # a file
git rm -r --cached venv             # a folder
echo ".env" >> .gitignore
echo "venv/" >> .gitignore
git commit -m "Stop tracking local files"
```

## Rewrite history (optional, solo repos)

Only after revoking any secrets, and only if you accept that existing clones, forks and PRs break.

```bash
pip install git-filter-repo
git filter-repo --path mysite/db.sqlite3 --invert-paths      # remove a file from every commit
git remote add origin https://github.com/USER/REPO.git       # filter-repo removes the remote
git push --force --all
```

GitHub may still serve old commits from cached forks or pull requests for a while.

## A starter .gitignore

```
# Python
venv/
.venv/
__pycache__/
*.pyc
.env
*.sqlite3

# Node
node_modules/

# OS and editors
.DS_Store
Thumbs.db
.vscode/
.idea/
```

## A README that passes

```markdown
# Project Name

One or two sentences: what it does and who it's for.

![Screenshot](screenshot.png)

## Features
- ...

## Setup
    git clone https://github.com/USER/REPO.git
    cd REPO
    python -m venv venv
    source venv/bin/activate        # Windows: venv\Scripts\activate
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py runserver

## License
MIT
```

## requirements.txt saved as UTF-16

Windows PowerShell 5 writes UTF-16 with `>`. Regenerate in Git Bash, or in PowerShell use
`pip freeze | Out-File -Encoding utf8 requirements.txt`.

## Hard-coded local paths

Replace `C:\Users\<name>\project\data.csv` with a path relative to the code:
```python
from pathlib import Path
DATA = Path(__file__).resolve().parent / "data.csv"
```

## Ignoring a false positive

Check the line first: is it really fake? Then either add `launch-check: ignore` in a comment on that line:
```python
EXAMPLE_TOKEN = "ghp_exampleexampleexample"  # launch-check: ignore (documentation example)
```

or, for whole folders such as vendored code or test fixtures, add a `.launchcheckignore` file at the repo root.
One rule per line: a path (a folder ends with `/`, `*` wildcards work), then optionally which findings to skip:
```
# third-party SDK with sample keys
vendor/              SEC-*
tests/fixtures/      SEC-generic-secret SEC-jwt
docs/legacy.md
```
Without finding ids, everything in that path is skipped. Skipped findings are counted in the report and kept
in `findings.json` under `ignored`, so nothing disappears silently.

Already handled without any ignore: Supabase anon keys, documentation examples such as AWS's
`AKIAIOSFODNN7EXAMPLE`, masked values like `********`, and names that describe a credential rather than hold
one (`token_type = "bearer"`, `AUTH_HEADER = "Authorization"`).

## Run it in CI

`assets/launch-check.yml` is a ready-made GitHub Actions workflow: copy it to `.github/workflows/`.
It checks only what a pull request changes (`--diff-base`), checks everything including history on main,
fails on critical or high findings, and adds annotations to the PR.

| option | what it does |
|---|---|
| `--fail-on high` | exit 1 if there's a new critical or high finding (`critical`, `medium` and `low` also work) |
| `--diff-base origin/main` | only the files and commits changed since that ref; skips README/license checks |
| `--baseline findings.json` | findings already in that file are reported but don't fail the build |
| `--github-annotations` | print `::error`/`::warning` lines GitHub shows on the PR |
| `--sarif results.sarif` | SARIF 2.1.0 for GitHub code scanning (Security tab) |
| `--history-limit 500` | with `--history`, only the last 500 commits (very large repos) |

Exit codes: 0 nothing at or above `--fail-on`, 1 there is, 2 bad arguments (missing folder, unknown ref).

**Adopting it on a repo with existing findings:** run once, review the findings, commit the `findings.json`
(it contains no secret values, only masked previews and hashes), then add `--baseline` pointing at it.
