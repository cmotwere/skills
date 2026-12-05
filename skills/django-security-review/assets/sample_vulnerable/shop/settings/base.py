# Sample project with planted problems, used by selftest.py. Not a real application.
SECRET_KEY = "django-insecure-sample-key-for-selftest-only-0123456789"
DEBUG = True
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "corsheaders",
    "orders",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "shop",
        "USER": "shop",
        "PASSWORD": "Summer2026!",
        "HOST": "localhost",
    }
}

CORS_ALLOW_ALL_ORIGINS = True
SESSION_COOKIE_SECURE = False
AUTH_PASSWORD_VALIDATORS = []
