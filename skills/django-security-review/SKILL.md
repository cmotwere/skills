---
name: django-security-review
description: Security review of a Django project before it ships or goes public on GitHub. Scans settings (DEBUG, SECRET_KEY, ALLOWED_HOSTS, middleware, cookies, HTTPS, database passwords, CORS), code (SQL injection, CSRF exemptions, XSS via mark_safe or |safe, eval/pickle/shell=True, hard-coded API keys, open redirects), the git repo (committed .env, database files, virtualenvs) and the Django version. Writes a prioritised report with a fix for every finding. Use when asked to check, audit or harden a Django app, review settings.py, or check a repo before making it public or deploying it.
---

# Django security review

This skill **reads the project and reports. It never runs, imports or changes the project's code.**
Fixes are proposed and only applied when the person agrees.

The scanner is `scripts/scan.py` (Python 3.9+ standard library only). It parses settings with Python's
`ast` module, so it reads values without executing anything. First time on a machine? Run
`python scripts/selftest.py`. It should print 27/27 checks passed (25 if git isn't installed).

## 1. Run the scan

Point it at the folder that contains `manage.py`, or the repo root:

```bash
python scripts/scan.py path/to/project --out path/to/project-security-review
```

It prints a JSON summary (counts per severity and the top findings) and writes `report.md` and
`findings.json` to `--out`. Keep the output folder outside the repo, or add it to `.gitignore`.

Repository checks (committed `.env`, database files, virtualenvs) only run when the project is a
git repo and `git` is installed. The summary's `git_checks` field says whether they ran.

## 2. Explain what matters

Read `findings.json`, then tell the person, in this order:
1. **Critical and high findings first**, each in one plain sentence: what it is, why it matters
   for *their* project, and the fix. Group repeats (e.g. "C05 appears in 3 files").
2. **Medium findings** briefly.
3. **Low findings** as a short list, or skip them if there are many higher ones.

Rules for the explanation:
- **Use only what the scan found.** Don't add issues from general knowledge as if the scan found
  them. If you notice something else while reading code, label it clearly as your own observation.
- **Watch for false positives.** The code checks are pattern-based. Before reporting a C02/C03/C04/C05
  finding as real, open the file and look at the line. A `|safe` on content the developer controls
  (a CMS field only admins edit) is a judgement call, not a definite bug; say so.
- **Development settings:** findings in files named like `local.py`, `dev.py`, `test.py` are downgraded
  to low. Ask which settings file production uses if it isn't clear.
- **Secrets already committed:** if S02, S07, C05 or R02 fired and the repo has ever been pushed, say
  plainly that removing the secret from the current code isn't enough. The value is in the git history,
  so it must be **rotated** (replaced with a new one), and the old one revoked.

`references/checks.md` explains each check with fuller fix examples.

## 3. Fix, with permission

Offer to apply fixes. For each one the person approves:
- Make the smallest change that fixes it, usually the snippet from the report.
- For settings moved to environment variables, also show how to set them locally
  (a `.env` file that is git-ignored, or `export VAR=...`) and say the app will fail to start until they do.
- For committed files (R01, R02, R03), use `git rm --cached <file>` so the local copy stays, and add the
  pattern to `.gitignore`. Never delete the person's local database or `.env`.
- Never rewrite git history (filter-repo, force-push) unless the person asks for it explicitly and
  understands that collaborators' clones will break.

Then **run the scan again** and show the before and after counts.

## 4. Be honest about coverage

End with one line: the scan covers common configuration and code mistakes. It does not test
authentication flows, permissions on each view, business logic, or third-party packages for known
vulnerabilities (suggest `pip-audit` for that).

## Don'ts

- Don't run the project, its tests, or `manage.py` commands as part of the review.
- Don't print secret values in your reply. Refer to them by file and line.
- Don't mark the project "secure". Say what was checked and what was found.
