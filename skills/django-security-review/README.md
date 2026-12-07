# django-security-review

**Security review for a Django project, without running it.** Risky settings, SQL injection, XSS, hard-coded
secrets, committed `.env` and database files, and unsupported Django versions, each with a severity, the
file and line, and a fix.

**Best for:** Django developers before a deploy or a public release · reviewing someone else's project ·
gating pull requests in CI

![Example report](../../docs/images/django-security-review.png)

## Install

```bash
npx skills add cmotwere/skills --skill django-security-review
```

Or copy this folder into `~/.claude/skills/django-security-review/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer (git for repository checks); no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **61/61 checks passed**.

## Ask it

- *"Review my Django project's security."*
- *"Is this settings.py safe for production?"*
- *"Check this repo for SQL injection."*

## What it checks

| Area | Examples |
|---|---|
| **Settings** | `DEBUG`, `SECRET_KEY` and `ALLOWED_HOSTS`, including risky defaults like `os.environ.get("SECRET_KEY", "dev-key")`; middleware, secure and HttpOnly cookies, HTTPS, database passwords, weak password hashers, CORS (and CORS with credentials), CSRF trusted origins, Django REST framework default permissions, debug toolbar |
| **SQL injection** | parses the code and follows a query built with f-strings, `+`, `+=`, `%` or `.format()` through variables to `execute()`, `.raw()`, `.extra()` or `RawSQL()`. Parameterised queries are never flagged. |
| **Other code** | XSS (`mark_safe`, `\|safe`, request data in `HttpResponse`), mass assignment (`create(**request.POST)`, `fields = "__all__"`), SSRF, path traversal, unverified JWTs, `verify=False`, `random` used for tokens, `eval`/`pickle`, unhardened XML parsing, hard-coded API keys (masked), open redirects, `@csrf_exempt`, admin at `/admin/` |
| **Repository** | committed `.env` files, databases and virtualenvs |
| **Dependencies** | Django versions past their support period or ending soon, lower bounds that allow them, in `requirements.txt`, `pyproject.toml` or `Pipfile` |

**Severity with context:** a real key or password committed to git is critical; development settings, tests and
migrations are low; CORS allow-all is worse with credentials. Each finding also has a category, its OWASP Top 10
(2021) area and a confidence (certain, likely, needs review), so you know which ones to double-check.

## How it relates to `manage.py check --deploy`

Django's `check --deploy` checks the settings of a running app and is authoritative for those. This scan
works without importing or running anything, so it works on any checkout, and it also covers code,
repository and dependency problems. Run both when you can.

## What you get

`report.md` and `report.html`: a verdict, a "fix these first" list, findings by category with OWASP areas, and each
finding grouped (one item for the same issue in five views) with the file, line and fix. Plus `findings.json`.
See a real one: [examples/sample_report.md](examples/sample_report.md) · [.html](examples/sample_report.html) (a sample project with planted problems).
For CI: `--fail-on high` exits with code 1 on high or critical findings, and `--sarif` feeds GitHub code scanning.

## What it never does

It never runs, imports or changes your project, and it never prints secret values.

## Folder layout

```
django-security-review/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         sample inputs used by the self-test
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
