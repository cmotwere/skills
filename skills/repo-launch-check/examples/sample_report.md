# Repo launch check: demo-app

**NOT READY: fix 5 critical and 1 high issue(s) first.**

| Critical | High | Medium | Low |
|---|---|---|---|
| 5 | 1 | 11 | 2 |

Scanned 12 tracked files and 3 commits of history.

## Critical (5)

### .env file committed
`.env`

1 file(s). Environment files hold passwords and keys. Rotate every value in it, then stop tracking it.

**Fix:** git rm -r --cached ".env" and add it to .gitignore.

### GitHub token in git history (not in current files)
`deploy.py`

Added in commit 10cbc91 2026-12-06, removed in 074c27f 2026-12-06: ghp_a1…R8. Deleting it later doesn't remove it from history, so anyone who clones the repo can still find it.

**Fix:** Revoke and replace the credential. Rewriting history (git filter-repo) is optional once the credential is dead, and breaks existing clones.

### AWS access key in the code
`config.py` line 1

Looks like a real credential (AKIAQ3…1V). It has been in the git history since commit db6af07 2026-12-06.

**Fix:** Move it to an environment variable or a git-ignored config file, then revoke and replace it: anyone who has seen the repo may have it.

### Database URL with a password in the code
`config.py` line 4

Looks like a real credential (postgr…s@). It has been in the git history since commit db6af07 2026-12-06.

**Fix:** Move it to an environment variable or a git-ignored config file, then revoke and replace it: anyone who has seen the repo may have it.

### Django SECRET_KEY in the code
`app/prod_settings.py` line 1

Looks like a real credential (SECRET…K"). It has been in the git history since commit db6af07 2026-12-06.

**Fix:** Move it to an environment variable or a git-ignored config file, then revoke and replace it: anyone who has seen the repo may have it.

## High (1)

### README is wrapped in a code block
`README.md` line 1

It starts with ``` so GitHub shows it as raw text instead of formatted headings.

**Fix:** Delete the opening ``` line and the matching closing ``` at the end.

## Medium (11)

### requirements file saved as UTF-16
`requirements.txt`

pip on Linux and many tools can't read it (Windows PowerShell 5 'pip freeze >' does this).

**Fix:** Re-save as UTF-8: in Git Bash run pip freeze > requirements.txt, or 'Save with encoding' in VS Code.

### README links to a missing file
`README.md` line 14

'docs/screen.png' isn't in the repo, so the link or image is broken.

**Fix:** Fix the path, or commit the file it points to.

### No license
`LICENSE`

Without a license, nobody may legally use, copy or modify the code, even if it's public.

**Fix:** Add a LICENSE file. MIT is the common choice for portfolio projects (GitHub: Add file > Create new file > LICENSE > Choose a license template).

### README is very short
`README.md`

Only 24 words.

**Fix:** Explain what the project does, why, and how to run it.

### Clone command points at a different repo
`README.md` line 9

README says someoneelse/demo-app, but this repo is someone/demo-app.

**Fix:** Use: git clone https://github.com/someone/demo-app.git

### Large file
`data.bin`

11.0 MB. Large files slow every clone; GitHub rejects files over 100 MB.

**Fix:** Remove it from the repo and store it elsewhere (a release asset, cloud storage or Git LFS).

### Virtual environment folder committed
`venv/`

1 file(s). Virtual environments are machine-specific. Others recreate them from requirements.txt.

**Fix:** git rm -r --cached "venv/" and add it to .gitignore.

### No .gitignore
`.gitignore`

Without one, secrets, databases and dependency folders get committed by accident.

**Fix:** Add a .gitignore for your stack (GitHub keeps templates at github.com/github/gitignore).

### Database file still in git history
`db.sqlite3`

Added in commit 10cbc91 and later deleted, but every clone still contains it. Databases can hold user accounts, password hashes and personal data. Load demo data from a fixture or seed script instead.

**Fix:** If it held secrets, revoke them. If it held personal data or password hashes, consider rewriting history with git filter-repo (this breaks existing clones), or accept the risk for demo data.

### Hard-coded path from your computer
`run_server.bat` line 1

'C:\Users\<name>' only exists on your machine, and reveals your username.

**Fix:** Use a relative path, or read it from an environment variable.

### Django SECRET_KEY in the code
`app/settings.py` line 1

Looks like a real credential (SECRET…0"). It's Django's default development key: low risk if it was never used in production, but generate a new one for any deployment. It has been in the git history since commit db6af07 2026-12-06.

**Fix:** Move it to an environment variable or a git-ignored config file, then revoke and replace it: anyone who has seen the repo may have it.

## Low (2)

### Placeholder text left in README
`README.md` line 12

Line: > Add screenshots here

**Fix:** Replace it with the real content or remove it.

### Hard-coded password or API key in the code
`tests/test_login.py` line 1

Looks like a real credential (passwo…5"). It's in a test file, where this is usually a fake fixture; make sure it isn't real. It has been in the git history since commit db6af07 2026-12-06.

**Fix:** Move it to an environment variable or a git-ignored config file, then revoke and replace it: anyone who has seen the repo may have it.

---
Automated checks only. A clean result means none of these known problems were found, not that the repo is guaranteed safe. A false alarm? Add `launch-check: ignore` to the line, or the path to `.launchcheckignore`.