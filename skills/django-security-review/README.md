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

Check it works on your machine: `python scripts/selftest.py` should print **33/33 checks passed**.

## Ask it

- *"Review my Django project's security."*
- *"Is this settings.py safe for production?"*
- *"Check this repo for SQL injection."*

## What it checks

| Area | Examples |
|---|---|
| **Settings** | `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, CSRF and security middleware, secure cookies, HTTPS, database passwords, CORS, password validators |
| **SQL injection** | parses the code and follows a query built with f-strings, `+`, `+=`, `%` or `.format()` through variables to `execute()`, `.raw()`, `.extra()` or `RawSQL()`. Parameterised queries are never flagged. |
| **Other code** | `@csrf_exempt`, `mark_safe` and `\|safe`, `eval`, `pickle`, `shell=True`, hard-coded API keys, open redirects |
| **Repository** | committed `.env` files, databases and virtualenvs |
| **Dependencies** | Django versions past their support period, UTF-16 requirements files |

Findings in development settings files (`local.py`, `dev.py`) and credentials in test files are
downgraded automatically.

## How it relates to `manage.py check --deploy`

Django's `check --deploy` checks the settings of a running app and is authoritative for those. This scan
works without importing or running anything, so it works on any checkout, and it also covers code,
repository and dependency problems. Run both when you can.

## What you get

`report.md` and `findings.json`. See a real one: [examples/sample_report.md](examples/sample_report.md)
(a sample project with planted problems). For CI: `--fail-on high` exits with code 1 on high or critical findings.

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
