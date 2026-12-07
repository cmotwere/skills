# Django security review

Project: `sample_project` · 13 files read · git checks ran

**NOT READY for production: fix 3 critical and 20 high finding(s) first.**

| Critical | High | Medium | Low |
|---|---|---|---|
| 3 | 20 | 22 | 6 |

## Fix these first

1. CRITICAL C05 Live API key in the code (orders/api.py)
2. CRITICAL R02 .env file is committed (.env)
3. CRITICAL S07 Database password is written in the code (shop/settings/base.py)
4. HIGH D01 Django 4.1.7 no longer gets security fixes (requirements.txt)
5. HIGH R01 Database file is committed (db.sqlite3)
6. HIGH S01 DEBUG is hard-coded to True (shop/settings/base.py)
7. HIGH S02 SECRET_KEY is written in the code (shop/settings/base.py)
8. HIGH S02 SECRET_KEY falls back to a key written in the code (shop/settings/production.py)
9. HIGH S04b CsrfViewMiddleware is missing from MIDDLEWARE (shop/settings/base.py)
10. HIGH S08 CORS_ALLOW_ALL_ORIGINS is True with CORS_ALLOW_CREDENTIALS (shop/settings/production.py)

## By category

| Category | Critical | High | Medium | Low |
|---|---|---|---|---|
| Secrets | 3 | 3 |  | 1 |
| Injection |  | 9 | 4 |  |
| Access control |  | 2 | 8 |  |
| Configuration |  | 2 | 6 | 3 |
| Authentication |  | 2 | 1 | 1 |
| Repository |  | 1 |  |  |
| Dependencies |  | 1 |  |  |
| Transport security |  |  | 3 | 1 |

OWASP Top 10 (2021) areas with findings: A01 Broken Access Control (C01, C06, C07, C08, C09, C13, S08, S12, S13); A02 Cryptographic Failures (C10, C11, S02, S05a, S05b, S06, S10); A03 Injection (C02, C03, C14); A05 Security Misconfiguration (R01, R02, S01, S03, S04a, S04b, S04c, S11, S15, U01); A06 Vulnerable and Outdated Components (D01); A07 Identification and Authentication Failures (C05, C15, S07, S09); A08 Software and Data Integrity Failures (C04); A10 Server-Side Request Forgery (C12).

Confidence: **certain** = read from a setting or file; **likely** = a strong code pattern; **needs review** = a pattern that is sometimes intended. Open the line before calling it a bug.

## Critical (3)

### C05: Live API key in the code
*Secrets · A07 Identification and Authentication Failures · confidence: certain*

`orders/api.py` line 10

A credential appears as a literal value. It has the format of a real provider key.  Line: AWS_ACCESS_KEY_ID = "AKIA…LE"

_Note: This file is committed to git, so the value is in the history: rotate it, removing it isn't enough._

**Fix:**
```
Move it to an environment variable, then revoke and replace the exposed one.
```

### R02: .env file is committed
*Secrets · A05 Security Misconfiguration · confidence: certain*

`.env`

Environment files usually hold passwords and keys, and anyone with the repo can read them.

**Fix:**
```
git rm --cached .env, add it to .gitignore, then rotate every secret it contained.
```

### S07: Database password is written in the code
*Secrets · A07 Identification and Authentication Failures · confidence: certain*

`shop/settings/base.py` line 27

The database password is a literal string.

_Note: This file is committed to git, so the value is in the history: rotate it, removing it isn't enough._

**Fix:**
```
'PASSWORD': os.environ['DB_PASSWORD']
```

## High (20)

### D01: Django 4.1.7 no longer gets security fixes
*Dependencies · A06 Vulnerable and Outdated Components · confidence: certain*

`requirements.txt` line 1

Releases before 5.2 are past their support period (as of December 2026). Confirm at https://www.djangoproject.com/download/#supported-versions

**Fix:**
```
Upgrade to a supported release (5.2 LTS, 6.0 or 6.1) and run your tests.
```

### R01: Database file is committed
*Repository · A05 Security Misconfiguration · confidence: certain*

`db.sqlite3`

It can contain user accounts, password hashes and personal data.

**Fix:**
```
git rm --cached db.sqlite3 and add *.sqlite3 to .gitignore. Load demo data from a fixture instead.
```

### S01: DEBUG is hard-coded to True
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/base.py` line 3

With DEBUG on, any error page shows settings, file paths and code to visitors.

**Fix:**
```
DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set
```

### S02: SECRET_KEY is written in the code
*Secrets · A02 Cryptographic Failures · confidence: certain*

`shop/settings/base.py` line 2

It is the default development key from startproject. Anyone with the code can forge sessions, password reset links and signed data.

**Fix:**
```
SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # then generate a new key; the old one is in your git history
```

### S02: SECRET_KEY falls back to a key written in the code
*Secrets · A02 Cryptographic Failures · confidence: certain*

`shop/settings/production.py` line 4

If the environment variable is ever missing, the site silently uses a key anyone with the code knows, and can then forge sessions and password reset links.

**Fix:**
```
SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # fail loudly instead of falling back
```

### S04b: CsrfViewMiddleware is missing from MIDDLEWARE
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/base.py` line 15

django.middleware.csrf.CsrfViewMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.csrf.CsrfViewMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S08: CORS_ALLOW_ALL_ORIGINS is True with CORS_ALLOW_CREDENTIALS
*Access control · A01 Broken Access Control · confidence: certain*

`shop/settings/production.py` line 38

Any website can call your API from a visitor's browser, with the visitor's cookies, so it can act as them.

**Fix:**
```
CORS_ALLOWED_ORIGINS = ['https://your-frontend.example']
```

### S10: Passwords are hashed with a weak algorithm
*Authentication · A02 Cryptographic Failures · confidence: certain*

`shop/settings/production.py` line 29

The first entry of PASSWORD_HASHERS (MD5PasswordHasher) is used for every new password; it can be cracked quickly if the database leaks.

**Fix:**
```
Remove PASSWORD_HASHERS to use Django's default (PBKDF2), or put Argon2PasswordHasher first.
```

### C02: SQL built from a string (possible SQL injection) (5 places)
*Injection · A03 Injection · confidence: likely*

- `orders/views.py` line 23: The SQL is built with an f-string and passed to execute().  Line: cursor.execute(f"SELECT id, name FROM orders_order WHERE name LIKE '%{term}%'")

- `orders/views.py` line 30: The SQL is built with %-formatting and passed to raw().  Line: return Order.objects.raw("SELECT * FROM orders_order WHERE id = %s" % order_id)

- `orders/views.py` line 58: The SQL is built with an f-string on line 56 and passed to execute().  Line: cursor.execute(sql)

- `orders/views.py` line 68: The SQL is built with string concatenation (+=) on line 66 and passed to execute().  Line: cursor.execute(sql)

- `orders/views.py` line 74: The SQL is built with .format() and passed to raw().  Line: return Order.objects.raw("SELECT * FROM orders_order WHERE ref = '{}'".format(request.GET["ref"]))

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C05: Secret or API key in the code
*Secrets · A07 Identification and Authentication Failures · confidence: likely*

`orders/views.py` line 11

A credential appears as a literal value.  Line: SHIPPING_API_KEY = "demo…42"

**Fix:**
```
Move it to an environment variable, then revoke and replace the exposed one.
```

### C07: Model saved straight from request data (mass assignment)
*Access control · A01 Broken Access Control · confidence: likely*

`orders/api.py` line 14

Users can set any field, including ones like is_staff, owner or price.  Line: return Order.objects.create(**request.POST.dict())

**Fix:**
```
Validate with a form or serializer that lists the allowed fields, then save its cleaned data.
```

### C12: Server fetches a URL taken from the request (SSRF)
*Injection · A10 Server-Side Request Forgery · confidence: likely*

`orders/api.py` line 22

Users can make your server call internal addresses, such as cloud metadata services or admin panels.  Line: return requests.get(request.GET["url"], timeout=5).text

**Fix:**
```
Only fetch URLs from an allow-list of hosts, and block private IP ranges.
```

### C13: File path taken from the request (path traversal)
*Injection · A01 Broken Access Control · confidence: likely*

`orders/api.py` line 26

A name like ../../.env can read any file the app can read.  Line: return FileResponse(open("/srv/exports/" + request.GET["name"], "rb"))

**Fix:**
```
Look the file up by ID in the database, or use django.utils._os.safe_join() and check the result.
```

### C15: JWT signature not checked
*Authentication · A07 Identification and Authentication Failures · confidence: likely*

`orders/api.py` line 43

Anyone can make a token that says they are any user.  Line: return jwt.decode(token, options={"verify_signature": False})

**Fix:**
```
jwt.decode(token, key, algorithms=['HS256'])  # always verify, with an explicit algorithm
```

### C04: Dangerous function call (2 places)
*Injection · A08 Software and Data Integrity Failures · confidence: needs review*

- `orders/views.py` line 16: This can run arbitrary code if any part of the input comes from a user.  Line: data = pickle.loads(request.body)

- `orders/views.py` line 38: This can run arbitrary code if any part of the input comes from a user.  Line: subprocess.run("zip orders.zip " + request.GET.get("name", "x"), shell=True)

**Fix:**
```
Use ast.literal_eval, json, yaml.safe_load, or subprocess with a list of arguments.
```

## Medium (22)

### S01: DEBUG is on unless an environment variable turns it off
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/production.py` line 5

If the variable is missing on the server (a new host, a typo), the site runs with DEBUG on and error pages show settings and code.

**Fix:**
```
DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless explicitly set
```

### S03: ALLOWED_HOSTS accepts any host
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/base.py` line 4

'*' disables Host header validation, which enables cache poisoning and password-reset link attacks.

**Fix:**
```
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')
```

### S03: ALLOWED_HOSTS accepts any host unless a variable is set
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/production.py` line 6

'*' disables Host header validation, which enables cache poisoning and password-reset link attacks.

**Fix:**
```
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')
```

### S04a: SecurityMiddleware is missing from MIDDLEWARE
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/base.py` line 15

django.middleware.security.SecurityMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.security.SecurityMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S04c: XFrameOptionsMiddleware is missing from MIDDLEWARE
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/base.py` line 15

django.middleware.clickjacking.XFrameOptionsMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.clickjacking.XFrameOptionsMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S05a: SESSION_COOKIE_SECURE is not set
*Transport security · A02 Cryptographic Failures · confidence: certain*

`shop/settings/base.py`

Cookies may be sent over plain HTTP, where they can be intercepted.

**Fix:**
```
SESSION_COOKIE_SECURE = not DEBUG  # True in production behind HTTPS
```

### S05b: CSRF_COOKIE_SECURE is not set
*Transport security · A02 Cryptographic Failures · confidence: certain*

`shop/settings/base.py`

Cookies may be sent over plain HTTP, where they can be intercepted.

**Fix:**
```
CSRF_COOKIE_SECURE = not DEBUG  # True in production behind HTTPS
```

### S08: CORS_ALLOW_ALL_ORIGINS is True
*Access control · A01 Broken Access Control · confidence: certain*

`shop/settings/base.py` line 32

Any website can call your API from a visitor's browser.

**Fix:**
```
CORS_ALLOWED_ORIGINS = ['https://your-frontend.example']
```

### S11: Session cookie readable by JavaScript
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/production.py` line 41

SESSION_COOKIE_HTTPONLY = False. Any XSS bug can then steal users' sessions.

**Fix:**
```
Delete the SESSION_COOKIE_HTTPONLY line (the default is safe).
```

### S12: CSRF_TRUSTED_ORIGINS trusts plain HTTP or any site
*Access control · A01 Broken Access Control · confidence: certain*

`shop/settings/production.py` line 40

Trusted: http://shop.example.com. Forms posted from these origins skip the CSRF origin check.

**Fix:**
```
List only your own HTTPS origins, e.g. CSRF_TRUSTED_ORIGINS = ['https://shop.example.com']
```

### S13: API views are public unless each one says otherwise
*Access control · A01 Broken Access Control · confidence: certain*

`shop/settings/production.py` line 8

Django REST framework's default permission is AllowAny, and REST_FRAMEWORK doesn't change it, so any view that forgets permission_classes is open to everyone.

**Fix:**
```
REST_FRAMEWORK = {'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated']}  # then open up public views one by one
```

### C06: Redirect target taken from the request (open redirect) (2 places)
*Access control · A01 Broken Access Control · confidence: likely*

- `orders/views.py` line 39: Attackers can send users to any site through your domain.  Line: return redirect(request.GET.get("next", "/"))

- `orders/views.py` line 43: Attackers can send users to any site through your domain.  Line: return HttpResponseRedirect(request.GET["next"])

**Fix:**
```
Check the URL with url_has_allowed_host_and_scheme() before redirecting.
```

### C02: SQL built from a string (possible SQL injection)
*Injection · A03 Injection · confidence: likely*

`orders/views.py` line 79

The SQL is built with an f-string and passed to execute(). Only UPPER_CASE constants are inserted, so it's safe if those never come from user input or the database.  Line: cursor.execute(f"SELECT COUNT(*) FROM {TABLE}")

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C10: TLS certificate checking turned off
*Transport security · A02 Cryptographic Failures · confidence: likely*

`orders/api.py` line 34

Anyone on the network path can impersonate the server and read or change the data.  Line: return requests.get("https://partner.example.com/feed", verify=False, timeout=5).json()

**Fix:**
```
Remove verify=False. For an internal certificate, pass verify='/path/to/ca.pem'.
```

### C14: Request data written straight into the response (XSS)
*Injection · A03 Injection · confidence: likely*

`orders/api.py` line 30

HttpResponse doesn't escape anything, so a link with a script in it runs in the visitor's browser.  Line: return HttpResponse(f"<h1>Hello {request.GET.get('name')}</h1>")

**Fix:**
```
Render a template (auto-escaped), or use django.utils.html.escape() / format_html().
```

### C03: Auto-escaping is bypassed (2 places)
*Injection · A03 Injection · confidence: needs review*

- `orders/templates/orders/note.html` line 1: Content is marked safe, so any user input in it can run as script (XSS).  Line: <p>{{ order.customer_note|safe }}</p>

- `orders/views.py` line 34: Content is marked safe, so any user input in it can run as script (XSS).  Line: return mark_safe(request.GET.get("msg", ""))

**Fix:**
```
Escape user content with format_html(), or keep auto-escaping on.
```

### C01: View is exempt from CSRF protection
*Access control · A01 Broken Access Control · confidence: needs review*

`orders/views.py` line 14

Forms posting to this view are not protected against cross-site request forgery.  Line: @csrf_exempt

**Fix:**
```
Remove @csrf_exempt. For a JSON API, use token authentication instead.
```

### C08: Query filtered on any field the user chooses
*Access control · A01 Broken Access Control · confidence: needs review*

`orders/api.py` line 18

Users can filter on fields they shouldn't see (password__startswith=...) and learn values one character at a time.  Line: return Order.objects.filter(**request.GET.dict())

**Fix:**
```
Allow-list the filter fields, e.g. with django-filter's FilterSet and explicit fields.
```

### C09: Form or serializer accepts every model field
*Access control · A01 Broken Access Control · confidence: needs review*

`orders/serializers.py` line 10

Every field, including ones added to the model later, can be set by whoever submits it.  Line: fields = "__all__"

**Fix:**
```
List the fields explicitly: fields = ['name', 'email']
```

### C11: Predictable random numbers used for a secret
*Authentication · A02 Cryptographic Failures · confidence: needs review*

`orders/api.py` line 38

The random module is predictable; codes and tokens made with it can be guessed.  Line: reset_token = "".join(random.choice("0123456789") for _ in range(6))

**Fix:**
```
Use the secrets module: secrets.token_urlsafe(32) or secrets.randbelow(10**6).
```

## Low (6)

### S01: DEBUG is hard-coded to True
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/local.py` line 3

With DEBUG on, any error page shows settings, file paths and code to visitors.

_Note: Found in a settings file named for development or tests; lower risk if it is never used in production._

**Fix:**
```
DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set
```

### S06: No HTTPS enforcement settings
*Transport security · A02 Cryptographic Failures · confidence: certain*

`shop/settings/base.py`

Neither SECURE_SSL_REDIRECT nor SECURE_HSTS_SECONDS is set. Fine if your web server (Caddy, Nginx) already redirects to HTTPS.

**Fix:**
```
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 3600  # raise once HTTPS is stable
```

### S09: Password validation is turned off
*Authentication · A07 Identification and Authentication Failures · confidence: certain*

`shop/settings/base.py` line 34

AUTH_PASSWORD_VALIDATORS is empty, so users can choose passwords like '123'.

**Fix:**
```
Restore the four default validators from a new startproject.
```

### S15: django-debug-toolbar is in the main INSTALLED_APPS
*Configuration · A05 Security Misconfiguration · confidence: certain*

`shop/settings/production.py` line 8

It shows SQL, settings and request data. It only appears for INTERNAL_IPS with DEBUG on, but it belongs in development settings.

**Fix:**
```
Add it in your development settings file only.
```

### U01: Admin is at the default /admin/ address
*Configuration · A05 Security Misconfiguration · confidence: certain*

`orders/urls.py` line 8

Bots try /admin/ on every site. A different address cuts the noise and password guessing; it isn't real protection on its own, so keep strong passwords and consider 2FA for staff.

**Fix:**
```
path(os.environ.get('DJANGO_ADMIN_URL', 'admin/'), admin.site.urls)
```

### C05: Secret or API key in the code (test or migration)
*Secrets · A07 Identification and Authentication Failures · confidence: likely*

`orders/tests.py` line 3

A credential appears as a literal value. It's in a test or migration file, where this is usually deliberate; make sure it can't reach production data.  Line: client.login(username="alice", password="pass12345")  # launch-check: ignore (sample fixture)

**Fix:**
```
Move it to an environment variable, then revoke and replace the exposed one.
```

---
Automated checks only: review authentication, permissions on each view and business logic separately, and run `pip-audit` for known vulnerabilities in your dependencies.