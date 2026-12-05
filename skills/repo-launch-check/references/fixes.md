# Fixes

## A secret was committed

1. **Revoke and replace it at the provider first.** This is the only fix that protects you.
   - GitHub token: Settings > Developer settings > Personal access tokens > delete, then create a new one
   - AWS key: IAM > Users > Security credentials > deactivate and delete the key
   - Stripe, OpenAI, Anthropic, Google, Slack: the API keys page of that service's dashboard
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

Add `launch-check: ignore` in a comment on that line:
```python
EXAMPLE_TOKEN = "ghp_exampleexampleexample"  # launch-check: ignore (documentation example)
```
