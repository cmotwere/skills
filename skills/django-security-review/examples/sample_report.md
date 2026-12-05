# Django security review

Project: `sample_project`

| Critical | High | Medium | Low |
|---|---|---|---|
| 1 | 14 | 12 | 4 |

## Critical (1)

### R02: .env file is committed
`.env`

Environment files usually hold passwords and keys, and anyone with the repo can read them.

**Fix:**
```
git rm --cached .env, add it to .gitignore, then rotate every secret it contained.
```

## High (14)

### R01: Database file is committed
`db.sqlite3`

It can contain user accounts, password hashes and personal data.

**Fix:**
```
git rm --cached db.sqlite3 and add *.sqlite3 to .gitignore. Load demo data from a fixture instead.
```

### C05: Secret or API key in the code
`orders/views.py` line 11

A credential appears as a literal value.  Line: SHIPPING_API_KEY = "demo-shipping-key-not-real-42"

**Fix:**
```
Move it to an environment variable, then revoke and replace the exposed one.
```

### C04: Dangerous function call
`orders/views.py` line 16

This can run arbitrary code if any part of the input comes from a user.  Line: data = pickle.loads(request.body)

**Fix:**
```
Use ast.literal_eval, json, yaml.safe_load, or subprocess with a list of arguments.
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 23

The SQL is built with an f-string and passed to execute().  Line: cursor.execute(f"SELECT id, name FROM orders_order WHERE name LIKE '%{term}%'")

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 30

The SQL is built with %-formatting and passed to raw().  Line: return Order.objects.raw("SELECT * FROM orders_order WHERE id = %s" % order_id)

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C04: Dangerous function call
`orders/views.py` line 38

This can run arbitrary code if any part of the input comes from a user.  Line: subprocess.run("zip orders.zip " + request.GET.get("name", "x"), shell=True)

**Fix:**
```
Use ast.literal_eval, json, yaml.safe_load, or subprocess with a list of arguments.
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 58

The SQL is built with an f-string on line 56 and passed to execute().  Line: cursor.execute(sql)

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 68

The SQL is built with string concatenation (+=) on line 66 and passed to execute().  Line: cursor.execute(sql)

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 74

The SQL is built with .format() and passed to raw().  Line: return Order.objects.raw("SELECT * FROM orders_order WHERE ref = '{}'".format(request.GET["ref"]))

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### D01: Django 4.1.7 may no longer get security fixes
`requirements.txt` line 1

Versions older than 5.2 are past their support period as of late 2026. Confirm at https://www.djangoproject.com/download/#supported-versions

**Fix:**
```
Upgrade to a supported release (5.2 LTS or newer) and run your tests.
```

### S02: SECRET_KEY is written in the code
`shop/settings/base.py` line 2

It is the default development key from startproject. Anyone with the code can forge sessions, password reset links and signed data.

**Fix:**
```
SECRET_KEY = os.environ['DJANGO_SECRET_KEY']  # then generate a new key; the old one is in your git history
```

### S01: DEBUG is hard-coded to True
`shop/settings/base.py` line 3

With DEBUG on, any error page shows settings, file paths and code to visitors.

**Fix:**
```
DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set
```

### S04b: CsrfViewMiddleware is missing from MIDDLEWARE
`shop/settings/base.py` line 15

django.middleware.csrf.CsrfViewMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.csrf.CsrfViewMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S07: Database password is written in the code
`shop/settings/base.py` line 27

The database password is a literal string.

**Fix:**
```
'PASSWORD': os.environ['DB_PASSWORD']
```

## Medium (12)

### C03: Auto-escaping is bypassed
`orders/templates/orders/note.html` line 1

Content is marked safe, so any user input in it can run as script (XSS).  Line: <p>{{ order.customer_note|safe }}</p>

**Fix:**
```
Escape user content with format_html(), or keep auto-escaping on.
```

### C01: View is exempt from CSRF protection
`orders/views.py` line 14

Forms posting to this view are not protected against cross-site request forgery.  Line: @csrf_exempt

**Fix:**
```
Remove @csrf_exempt. For a JSON API, use token authentication instead.
```

### C03: Auto-escaping is bypassed
`orders/views.py` line 34

Content is marked safe, so any user input in it can run as script (XSS).  Line: return mark_safe(request.GET.get("msg", ""))

**Fix:**
```
Escape user content with format_html(), or keep auto-escaping on.
```

### C06: Redirect target taken from the request (open redirect)
`orders/views.py` line 39

Attackers can send users to any site through your domain.  Line: return redirect(request.GET.get("next", "/"))

**Fix:**
```
Check the URL with url_has_allowed_host_and_scheme() before redirecting.
```

### C06: Redirect target taken from the request (open redirect)
`orders/views.py` line 43

Attackers can send users to any site through your domain.  Line: return HttpResponseRedirect(request.GET["next"])

**Fix:**
```
Check the URL with url_has_allowed_host_and_scheme() before redirecting.
```

### C02: SQL built from a string (possible SQL injection)
`orders/views.py` line 79

The SQL is built with an f-string and passed to execute(). Only UPPER_CASE constants are inserted, so it's safe if those never come from user input or the database.  Line: cursor.execute(f"SELECT COUNT(*) FROM {TABLE}")

**Fix:**
```
cursor.execute('SELECT ... WHERE id = %s', [user_id])  # pass values as params
```

### S05a: SESSION_COOKIE_SECURE is not set
`shop/settings/base.py`

Cookies may be sent over plain HTTP, where they can be intercepted.

**Fix:**
```
SESSION_COOKIE_SECURE = not DEBUG  # True in production behind HTTPS
```

### S05b: CSRF_COOKIE_SECURE is not set
`shop/settings/base.py`

Cookies may be sent over plain HTTP, where they can be intercepted.

**Fix:**
```
CSRF_COOKIE_SECURE = not DEBUG  # True in production behind HTTPS
```

### S03: ALLOWED_HOSTS accepts any host
`shop/settings/base.py` line 4

'*' disables Host header validation, which enables cache poisoning and password-reset link attacks.

**Fix:**
```
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')
```

### S04a: SecurityMiddleware is missing from MIDDLEWARE
`shop/settings/base.py` line 15

django.middleware.security.SecurityMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.security.SecurityMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S04c: XFrameOptionsMiddleware is missing from MIDDLEWARE
`shop/settings/base.py` line 15

django.middleware.clickjacking.XFrameOptionsMiddleware is not enabled.

**Fix:**
```
Add 'django.middleware.clickjacking.XFrameOptionsMiddleware' back to MIDDLEWARE (see the default order in a new startproject).
```

### S08: CORS_ALLOW_ALL_ORIGINS is True
`shop/settings/base.py` line 32

Any website can call your API from a visitor's browser.

**Fix:**
```
CORS_ALLOWED_ORIGINS = ['https://your-frontend.example']
```

## Low (4)

### C05: Secret or API key in the code (test file)
`orders/tests.py` line 3

A credential appears as a literal value. In a test file this is usually a fake fixture; make sure it isn't a real credential.  Line: client.login(username="alice", password="pass12345")  # launch-check: ignore (sample fixture)

**Fix:**
```
Move it to an environment variable, then revoke and replace the exposed one.
```

### S06: No HTTPS enforcement settings
`shop/settings/base.py`

Neither SECURE_SSL_REDIRECT nor SECURE_HSTS_SECONDS is set. Fine if your web server (Caddy, Nginx) already redirects to HTTPS.

**Fix:**
```
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 3600  # raise once HTTPS is stable
```

### S09: Password validation is turned off
`shop/settings/base.py` line 34

AUTH_PASSWORD_VALIDATORS is empty, so users can choose passwords like '123'.

**Fix:**
```
Restore the four default validators from a new startproject.
```

### S01: DEBUG is hard-coded to True
`shop/settings/local.py` line 3

With DEBUG on, any error page shows settings, file paths and code to visitors.

_Note: Found in a settings file named for development or tests; lower risk if it is never used in production._

**Fix:**
```
DEBUG = os.environ.get('DJANGO_DEBUG', '') == '1'  # off unless set
```

---
Automated checks only: review authentication, permissions and business logic separately.