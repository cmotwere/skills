# Deployment notes

## Several apps on one server

Each app gets its own service name, port, app root and site config. Generate them together so clashes are
caught before anything reaches the server:

```bash
python scripts/generate.py --config apps.json      # writes each app's deploy/ and SERVER.md
```

On the server, `server-check.sh` (step 1 of every DEPLOY.md) reads `/var/www/APPS.tsv`, the registry each guide's
last step appends to, and checks what's actually listening, running and configured. To see everything by hand:
`cat /var/www/APPS.tsv`, `ss -ltnp | grep 127.0.0.1`, `systemctl list-units --type=service | grep -i gunicorn`,
`docker compose ls`.

**Memory:** `--memory 512M` sets systemd's `MemoryMax` (or Compose's `mem_limit`). An app over its limit is
restarted instead of pushing the others into swap. Watch use with `systemd-cgtop` or `docker stats --no-stream`.

**One web server:** Caddy and Nginx can't both listen on ports 80 and 443. Pick the one already running; apps.json
refuses a mix.

## Docker

- The image is built from `deploy/Dockerfile` (python:3.12-slim; change the version on the first line if your
  app needs another). It runs as user 1000, never root.
- The container listens on 8000 inside; Compose publishes it on `127.0.0.1:PORT` only, so it isn't reachable from
  the internet except through the web server.
- `migrate` and `collectstatic` run each time the container starts (`docker-entrypoint.sh`).
- Static and media files are written to `/var/www/NAME/static` and `/var/www/NAME/media` on the host, which the web
  server serves directly. Those folders must be owned by uid 1000.
- SQLite must live in `/var/www/NAME/data` (mounted at `/data`), or every rebuild starts with an empty database.
  `settings_snippet.py` reads its path from `DJANGO_SQLITE_PATH`.
- psycopg2 (not `psycopg[binary]` or `psycopg2-binary`) needs build tools in the image: add
  `RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev` before `pip install`.
- Disk: old images pile up after many redeploys; `docker image prune` removes the unused ones.

## Nginx

- Debian/Ubuntu's Nginx reads `/etc/nginx/sites-enabled/`; the guide copies the site to `sites-available/NAME` and
  links it.
- certbot (`python3-certbot-nginx`) edits only this site's file to add HTTPS and the redirect, and installs a timer
  that renews certificates. Test renewal with `sudo certbot renew --dry-run`.
- Nginx runs as `www-data` and must be able to read the static folder. `/var/www/...` is readable by default; a
  folder under someone's home usually isn't (`namei -l PATH` shows which folder blocks it).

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
