# Deployment notes

## Several apps on one server

Each app gets its own service name, port, app root and Caddy block. Keep a list, e.g. in a comment at
the top of `/etc/caddy/Caddyfile`:

```
# portfolio   :8001  /var/www/portfolio
# shop-web  :8002  /var/www/shop-web
```

See what's already listening: `ss -ltnp | grep 127.0.0.1`. List Gunicorn services:
`systemctl list-units --type=service | grep -i gunicorn`.

## PostgreSQL instead of SQLite

```bash
sudo apt-get install -y postgresql
sudo -u postgres createuser --pwprompt NAME
sudo -u postgres createdb --owner NAME NAME
```

Add `psycopg[binary]` to requirements, add `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST=localhost` to
the server's `.env`, and read them in settings:

```python
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.environ["DB_NAME"], "USER": os.environ["DB_USER"],
    "PASSWORD": os.environ["DB_PASSWORD"], "HOST": os.environ.get("DB_HOST", "localhost"),
}}
```

## SQLite on the server

The database file is created by `migrate` inside the checkout (e.g. `/var/www/NAME/app/db.sqlite3`).
It must be git-ignored, or `git pull` will conflict with it. Back it up before redeploys that run
migrations: `cp db.sqlite3 ~/db-$(date +%F).sqlite3`.

## Media uploads

If the app accepts uploads, set `MEDIA_ROOT = BASE_DIR / "media"`, git-ignore `media/`, and pass
`--media-dir media` to generate.py if preflight didn't detect it. Caddy then serves `/media/` directly.
User uploads are never executed, but don't let users upload `.html` files to a folder on your main
domain unless you sanitise them.

## Firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
sudo ufw status
```

Gunicorn listens on 127.0.0.1 only, so its port doesn't need opening.

## Caddy not installed yet

Follow the official instructions for Ubuntu at https://caddyserver.com/docs/install (it adds Caddy's
apt repository). Then `sudo systemctl status caddy` should show it running.

## Workers

`--workers 3` suits a small VPS (1–2 GB RAM). A common rule is 2 × CPU cores + 1. Each worker uses
roughly the memory of one Django process, so watch `free -h` after raising it.

## Logs

- App: `sudo journalctl -u NAME -f` (follow live), `-n 100 --no-pager` (last 100 lines)
- Caddy: `sudo journalctl -u caddy -n 50 --no-pager`
