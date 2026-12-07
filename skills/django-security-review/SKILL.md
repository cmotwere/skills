---
name: django-security-review
description: Security review of a Django project before it ships or goes public on GitHub. Scans settings (DEBUG, SECRET_KEY including env fallbacks, ALLOWED_HOSTS, middleware, cookies, HTTPS, password hashers, CORS, CSRF trusted origins, Django REST framework permissions), code (SQL injection traced through variables, XSS, mass assignment, SSRF, path traversal, unverified JWTs, disabled TLS checks, weak randomness, eval/pickle, hard-coded API keys, open redirects), the git repo (committed .env and databases) and the Django version. Writes a prioritised report with a verdict, categories, OWASP Top 10 mapping, confidence and a fix for every finding. Use when asked to check, audit or harden a Django app, review settings.py, or check a repo before making it public or deploying it.
---

# Django security review

This skill **reads the project and reports. It never runs, imports or changes the project's code.**
Fixes are proposed and only applied when the person agrees.

The scanner is `scripts/scan.py` (Python 3.9+ standard library only). It parses settings with Python's
`ast` module, so it reads values without executing anything. First time on a machine? Run
`python scripts/selftest.py`. It should print 61/61 checks passed (fewer if git isn't installed).

## 1. Run the scan

Point it at the folder that contains `manage.py`, or the repo root:

```bash
python scripts/scan.py path/to/project --out path/to/project-security-review
```

It prints a JSON summary (a `verdict`, counts per severity, `fix_first`, how many findings `needs_review`) and
writes `report.md`, `report.html` and `findings.json` to `--out`. Add `--sarif file.sarif` for GitHub code scanning. Keep the output folder outside the repo, or add it to `.gitignore`.

Repository checks (committed `.env`, database files, virtualenvs) only run when the project is a
git repo and `git` is installed. The summary's `git_checks` field says whether they ran.

## 2. Explain what matters

Read `findings.json`, then tell the person, in this order:
0. **The verdict** from the summary, in one line.
1. **Critical and high findings first** (the report's "Fix these first" list), each in one plain sentence: what
   it is, why it matters for *their* project, and the fix. Repeats are already grouped ("C02 in 5 places").
2. **Medium findings** briefly.
3. **Low findings** as a short list, or skip them if there are many higher ones.

Rules for the explanation:
- **Use only what the scan found.** Don't add issues from general knowledge as if the scan found
  them. If you notice something else while reading code, label it clearly as your own observation.
- **Watch for false positives.** Each finding has a `confidence`. "certain" comes from a setting or a file;
  "likely" and "needs review" come from code patterns. Before reporting a code finding as real, open the file
  and look at the line. A `|safe` on content the developer controls (a CMS field only admins edit), or
  `fields = "__all__"` on a staff-only form, is a judgement call, not a definite bug; say so.
- **Severity already reflects context**: committed real secrets are critical, development settings, tests and
  migrations are low. Don't re-raise downgraded findings unless the person says that file runs in production.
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

## How this relates to `manage.py check --deploy`

Django's own `python manage.py check --deploy` checks the settings the running app actually ends up with
(DEBUG, HSTS, secure cookies, SSL redirect). It's authoritative for those, but it has to import the
project, so it needs the environment, dependencies and secrets in place.

This scan overlaps on settings on purpose, because it works on any checkout without running anything
(a repo straight from GitHub, or one that won't start). It also covers what `check --deploy` doesn't look at:
SQL built from strings, CSRF exemptions, XSS, hard-coded credentials, committed `.env` and database
files, and the Django version.

When the person has the project running locally, recommend running both: this scan first, then
`python manage.py check --deploy` with their production settings, and fix anything either one reports.
Don't run `manage.py` yourself as part of the review.

## How SQL injection is found (C02)

Python files are parsed, not just pattern-matched. Within each function, the scan follows a string built
with an f-string, `+`, `+=`, `%` or `.format()` and reports it where it reaches `cursor.execute()`,
`executemany()`, `.raw()`, `.extra()` or `RawSQL()`, even when it's built in a variable several lines earlier.
The finding says where the SQL was built and where it runs. A constant query with parameters
(`execute(sql, [value])`) is never flagged. If only UPPER_CASE constants are inserted (a table name, say),
it's reported as medium, since it's only a problem if those values can come from users.
It can't follow values across functions or files: a query passed in as a function argument isn't flagged.

## 4. Be honest about coverage

End with one line: the scan covers common configuration and code mistakes. It does not test
authentication flows, permissions on each view, business logic, or third-party packages for known
vulnerabilities (suggest `pip-audit` for that).

## Don'ts

- Don't run the project, its tests, or `manage.py` commands as part of the review.
- Don't print secret values in your reply. Refer to them by file and line.
- Don't mark the project "secure". Say what was checked and what was found.
