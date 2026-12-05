# Checks reference

Severity guide: **critical** = exposed now, act today; **high** = exploitable or leaks secrets;
**medium** = weakens protection; **low** = hygiene or depends on your hosting.

## Settings (S)

| ID | Check | Severity |
|---|---|---|
| S01 | `DEBUG = True` written as a literal | high |
| S02 | `SECRET_KEY` written as a literal string | high |
| S03 | `'*'` in `ALLOWED_HOSTS` | medium |
| S04a | `SecurityMiddleware` missing from `MIDDLEWARE` | medium |
| S04b | `CsrfViewMiddleware` missing | high |
| S04c | `XFrameOptionsMiddleware` missing | medium |
| S05a/b | `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` not set, or set to `False` | medium |
| S06 | Neither `SECURE_SSL_REDIRECT` nor `SECURE_HSTS_SECONDS` set | low |
| S07 | Literal `PASSWORD` in `DATABASES` | high |
| S08 | `CORS_ALLOW_ALL_ORIGINS = True` (or the old `CORS_ORIGIN_ALLOW_ALL`) | medium |
| S09 | `AUTH_PASSWORD_VALIDATORS = []` | low |

Findings in settings files whose name contains `dev`, `local`, `test` or `ci` are reported as **low**.

A settings pattern that passes every S check:

```python
import os

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")

SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG          # skip if your web server already redirects
SECURE_HSTS_SECONDS = 0 if DEBUG else 3600
```

Generate a new secret key with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

If Django sits behind a proxy that terminates HTTPS (Caddy, Nginx), also set
`SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, or `SECURE_SSL_REDIRECT` will loop.

## Code (C)

| ID | Check | Severity |
|---|---|---|
| C01 | `@csrf_exempt` | medium |
| C02 | SQL built with an f-string, `+`, `+=`, `%` or `.format()` that reaches `cursor.execute()`, `executemany()`, `.raw()`, `.extra()` or `RawSQL()`, directly or through a variable in the same function | high (medium if only UPPER_CASE constants are inserted) |
| C03 | `mark_safe(variable)`, `\|safe` in templates, `{% autoescape off %}` | medium |
| C04 | `eval(`, `exec(`, `pickle.load(s)`, `yaml.load` without `SafeLoader`, `shell=True` | high |
| C05 | Literal credentials: AWS/Stripe/Anthropic/GitHub key formats, or `*api_key*`, `*secret*`, `*password*`, `*token*` assigned a string of 6+ characters | high (low in test files) |
| C06 | `redirect(request.GET...)` / `HttpResponseRedirect(request.GET...)` | medium |

C02 is found by parsing each Python file and following strings through variables within a function
(files that can't be parsed fall back to a single-line pattern). Values passed in from another function
or file aren't followed. Test files are those named `test*.py` or `*_test.py`, or inside a `tests/` folder.

Lines that are comments, or contain `nosec`, are skipped. Add `# nosec` to a line only after deciding
it's safe, ideally with a reason: `# nosec: admin-only field`.

**SQL, the safe way:**
```python
cursor.execute("SELECT id FROM orders WHERE name LIKE %s", [f"%{term}%"])
Order.objects.raw("SELECT * FROM orders_order WHERE id = %s", [order_id])
```

**Escaping, the safe way:**
```python
from django.utils.html import format_html
format_html("<b>{}</b>", user_text)      # user_text is escaped
```

**Redirects, the safe way:**
```python
from django.utils.http import url_has_allowed_host_and_scheme
nxt = request.GET.get("next", "/")
if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
    nxt = "/"
return redirect(nxt)
```

## Repository (R)

Only checked when the project is a git repo and `git` is installed. Looks at **tracked** files.

| ID | Check | Severity |
|---|---|---|
| R01 | `*.sqlite3`, `*.sqlite`, `*.db` tracked | high |
| R02 | `.env` or `.env.*` tracked (except `.example`, `.sample`, `.template`) | critical |
| R03 | `venv/`, `.venv/` or `env/` tracked | low |
| R04 | No `.gitignore` | low |

Removing a tracked file but keeping it locally:
```bash
git rm --cached db.sqlite3
echo "db.sqlite3" >> .gitignore
git commit -m "Stop tracking the database"
```
The file stays in older commits. If it held secrets or personal data, rotate the secrets. Rewriting
history (`git filter-repo`) is possible but breaks everyone else's clones; only do it deliberately.

## Dependencies (D)

| ID | Check | Severity |
|---|---|---|
| D01 | Django pinned below 5.2 (`==`, `~=`, `<`, `<=`) | high |
| D01 | Django not pinned at all | low |
| D02 | `requirements*.txt` saved as UTF-16 (Windows PowerShell 5 `pip freeze >` does this) | low |

The supported-version cut-off is set in `OLDEST_SUPPORTED_DJANGO` at the top of `scan.py` and reflects
late 2026. Check https://www.djangoproject.com/download/#supported-versions and update it when Django
releases change. For known vulnerabilities in all packages, run `pip-audit -r requirements.txt`.

## Exit codes (CI)

`--fail-on high` makes the scan exit with code 1 if anything high or critical is found, so it can
gate a pull request:

```bash
python scripts/scan.py . --out /tmp/secreview --fail-on high
```
