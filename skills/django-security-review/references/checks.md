# Checks reference

Severity guide: **critical** = exposed now, act today; **high** = exploitable or leaks secrets;
**medium** = weakens protection; **low** = hygiene or depends on your hosting.

## How severity is adjusted

- **Committed secrets become critical.** A database password, a non-default `SECRET_KEY`, or a key in a real
  provider format (AWS, Stripe, GitHub, Slack, SendGrid, Google, OpenAI, Anthropic) in a file tracked by git
  is reported as critical: everyone who has cloned the repo has it, so it must be rotated.
- **Development and test code is downgraded to low**: settings files whose name has a `dev`, `local`, `test`
  or `ci` part (`local.py`, `settings_dev.py`), and code in test files or migrations.
- **Combinations raise severity**: allowing every CORS origin is medium, but high together with
  `CORS_ALLOW_CREDENTIALS = True`.

Every finding also has a **category** (Secrets, Injection, Access control, Configuration, Transport security,
Authentication, Repository, Dependencies), an **OWASP Top 10 (2021)** area, and a **confidence**:
**certain** (read from a setting or a file), **likely** (a strong code pattern), **needs review** (a pattern that
is sometimes intended, like `|safe` on admin-written content). Open the line before calling a "needs review"
finding a bug.

The report starts with a verdict, a "Fix these first" list (critical and high, certain findings first), a table
by category and the OWASP areas involved. Repeated findings (the same check in several places) are one item.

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
| S01 | `DEBUG` on unless a variable turns it off (`os.environ.get("DEBUG", "True") == "True"`, `config("DEBUG", default=True)`) | medium |
| S02 | `SECRET_KEY` falls back to a literal (`os.environ.get("SECRET_KEY", "...")`, `config(..., default="...")`) | high |
| S03 | `ALLOWED_HOSTS` defaults to `'*'` when a variable is missing | medium |
| S08 | `CORS_ALLOW_ALL_ORIGINS` together with `CORS_ALLOW_CREDENTIALS = True` | high |
| S10 | `PASSWORD_HASHERS` starts with an MD5, SHA1, unsalted or crypt hasher | high |
| S11 | `SESSION_COOKIE_HTTPONLY = False` | medium |
| S12 | `CSRF_TRUSTED_ORIGINS` lists a plain `http://` origin (other than localhost) or `https://*` | medium |
| S13 | `rest_framework` installed with no `DEFAULT_PERMISSION_CLASSES`, or `AllowAny` | medium |
| S14 | `SESSION_SERIALIZER` uses pickle | high |
| S15 | `debug_toolbar` in a non-development `INSTALLED_APPS` | low |
| S16 | `SECURE_CONTENT_TYPE_NOSNIFF = False`, or `SESSION_COOKIE_SAMESITE` / `CSRF_COOKIE_SAMESITE` = None | low |
| U01 | `path("admin/", admin.site.urls)` in a `urls.py` | low |

The `env_default` reader understands `os.environ.get`, `os.getenv`, python-decouple's `config(...)` and
django-environ's `env(...)` / `env.str/bool(...)`, including through `.lower()`, `.split(",")` and `str()`.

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
| C07 | `.create(**request.POST...)`, `.update(**request.data)` and similar: mass assignment | high |
| C08 | `.filter(**request.GET...)`: users choose the filter fields | medium |
| C09 | `fields = "__all__"` in a form or serializer (not in `admin.py`) | medium |
| C10 | `verify=False`, `ssl._create_unverified_context`, `CERT_NONE` | medium |
| C11 | `random.choice/randint/...` on a line about a token, password, OTP, reset or verification code | medium |
| C12 | `requests.get(request.GET[...])`, `httpx`, `urlopen(request...)`: server-side request forgery | high |
| C13 | `open(...request.GET...)`, `os.path.join(..., request.GET...)`, `FileResponse(open(request...))`: path traversal | high |
| C14 | `HttpResponse(f"...{request.GET...}")` or request data concatenated into `HttpResponse` | medium |
| C15 | `jwt.decode(..., options={"verify_signature": False})`, `verify=False`, `algorithms=["none"]` | high |
| C16 | `xml.dom.minidom`, `xml.sax`, `lxml.etree` parsing in a file that doesn't use defusedxml | low |

C04 also covers `marshal.loads`, `jsonpickle.decode` and `dill.loads`. C05 masks the middle of the value in
the report.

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
| D01 | A lower bound below 5.2 (`Django>=4.2`) that allows unsupported versions | low |
| D01 | Django not pinned at all | low |
| D03 | Pinned to a supported release whose support ends soon (6.0: April 2027) | low |

Read from `requirements*.txt`, `pyproject.toml` and `Pipfile` (Poetry's `^5.2` and `~5.2` count as `~=`).
| D02 | `requirements*.txt` saved as UTF-16 (Windows PowerShell 5 `pip freeze >` does this) | low |

The supported-version cut-off and support end dates are set in `OLDEST_SUPPORTED_DJANGO` and `SUPPORT_ENDS`
at the top of `scan.py` and reflect December 2026 (5.2 LTS: April 2028, 6.0: April 2027, 6.1: December 2027). Check https://www.djangoproject.com/download/#supported-versions and update it when Django
releases change. For known vulnerabilities in all packages, run `pip-audit -r requirements.txt`.

## Exit codes (CI)

`--fail-on high` makes the scan exit with code 1 if anything high or critical is found, so it can
gate a pull request:

```bash
python scripts/scan.py . --out /tmp/secreview --fail-on high --sarif /tmp/secreview/results.sarif
```

`--sarif` writes SARIF 2.1.0 for GitHub code scanning (`github/codeql-action/upload-sarif`).
