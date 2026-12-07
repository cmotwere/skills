#!/usr/bin/env python3
"""Generate deployment files for a Django project on an Ubuntu VPS.

Two choices, both with Gunicorn bound to 127.0.0.1 so only the web server can reach it:
  --runtime systemd (default)  Gunicorn in a virtualenv, managed by systemd
  --runtime docker             Gunicorn in a Docker container, managed by Docker Compose
  --proxy caddy (default)      Caddy in front: automatic HTTPS
  --proxy nginx                Nginx in front, HTTPS from Let's Encrypt with certbot

Writes into OUT (default PROJECT/deploy), depending on the choices:
  <name>.service            systemd unit running Gunicorn on 127.0.0.1:<port>         (systemd)
  Dockerfile, compose.yaml, docker-entrypoint.sh, Dockerfile.dockerignore              (docker)
  Caddyfile.<name>          Caddy site block: HTTPS, static/media files, reverse proxy (caddy)
  nginx.<name>.conf         Nginx server block for sites-available                     (nginx)
  env.example               environment variables the app reads (no real secrets)
  redeploy.sh               pull, update, restart, health check
  server-check.sh           run on the server first: port, name, domain and folder are free
  settings_snippet.py       production settings to add if preflight reported them missing
  DEPLOY.md                 first-deploy commands with every value filled in

Several apps: --config apps.json generates every app in the file, refuses clashing names, ports, domains
or folders, and writes SERVER.md, an overview of the whole server.

Nothing is sent to the server: the files are committed to the repo and used from the checkout there.

Usage:
    python generate.py PROJECT_DIR --name myapp --domain example.com --repo https://github.com/u/r.git
                       --user deploy [--port 8001] [--branch main] [--app-root /var/www/myapp]
                       [--runtime systemd|docker] [--proxy caddy|nginx] [--memory 512M]
                       [--workers 3] [--static-dir staticfiles] [--media-dir media] [--out DIR]
    python generate.py --config apps.json [--server-doc SERVER.md]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME_RX = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
DOMAIN_RX = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")
MEMORY_RX = re.compile(r"^\d+[KMG]$")
REGISTRY = "/var/www/APPS.tsv"


def preflight(project: Path) -> dict:
    out = subprocess.run([sys.executable, str(HERE / "preflight.py"), str(project)],
                         capture_output=True, text=True, encoding="utf-8")
    return json.loads(out.stdout)


def url_prefix(u: str) -> str:
    return "/" + u.strip("/") + "/"


def join(*parts) -> str:
    return "/".join(p.strip("/") if i else p.rstrip("/") for i, p in enumerate(parts) if p not in ("", "."))


# ------------------------------------------------------------------ paths
def paths(c: dict) -> dict:
    """Where things live on the server (and in the container)."""
    dj = "" if c["django_dir"] in ("", ".") else c["django_dir"]
    p = {"checkout": f"{c['app_root']}/app", "deploy_dir": f"{c['app_root']}/app/{c['out_rel']}",
         "django": join(f"{c['app_root']}/app", dj), "req": f"{c['app_root']}/app/{c['requirements']}"}
    if c["runtime"] == "docker":
        # static and media live on the host so the web server can serve them; the container writes to them
        p["static"], p["media"] = f"{c['app_root']}/static", f"{c['app_root']}/media"
        p["c_django"] = join("/app", dj)
    else:
        p["static"] = join(p["django"], c["static_dir"]) if c.get("static_dir") else ""
        p["media"] = join(p["django"], c["media_dir"]) if c.get("media_dir") else ""
    return p


# ------------------------------------------------------------------ files
def unit_file(c, p):
    mem = f"MemoryMax={c['memory']}\n" if c.get("memory") else ""
    return f"""[Unit]
Description=Gunicorn for {c['name']} ({c['domains'][0]})
After=network.target

[Service]
User={c['user']}
Group={c['user']}
WorkingDirectory={p['django']}
EnvironmentFile={c['app_root']}/.env
ExecStart={c['app_root']}/venv/bin/gunicorn {c['wsgi']}:application \\
    --bind 127.0.0.1:{c['port']} \\
    --workers {c['workers']} \\
    --timeout 60 \\
    --access-logfile - \\
    --error-logfile -
Restart=on-failure
RestartSec=5
# keep this app from affecting the others on the server
NoNewPrivileges=true
PrivateTmp=true
{mem}
[Install]
WantedBy=multi-user.target
"""


def caddy_file(c, p):
    static_block = ""
    if p["static"]:
        static_block += f"""
    handle_path {url_prefix(c['static_url'])}* {{
        root * {p['static']}
        file_server
    }}
"""
    if p["media"]:
        static_block += f"""
    handle_path {url_prefix(c['media_url'])}* {{
        root * {p['media']}
        file_server
    }}
"""
    return f"""
# --- {c['name']} (added by django-vps-deploy) ---
{", ".join(c['domains'])} {{
    encode gzip zstd
{static_block}
    handle {{
        reverse_proxy 127.0.0.1:{c['port']}
    }}
}}
# --- end {c['name']} ---
"""


def nginx_file(c, p):
    locs = ""
    if p["static"]:
        locs += f"""
    location {url_prefix(c['static_url'])} {{
        alias {p['static']}/;
        access_log off;
        expires 7d;
    }}
"""
    if p["media"]:
        locs += f"""
    location {url_prefix(c['media_url'])} {{
        alias {p['media']}/;
    }}
"""
    certbot = " ".join(f"-d {d}" for d in c["domains"])
    return f"""# {c['name']} (added by django-vps-deploy)
# HTTP only at first; HTTPS is added to this file by: sudo certbot --nginx {certbot}
server {{
    listen 80;
    listen [::]:80;
    server_name {" ".join(c['domains'])};
    client_max_body_size 20m;
{locs}
    location / {{
        proxy_pass http://127.0.0.1:{c['port']};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }}
}}
"""


def env_file(c):
    origins = ",".join(f"https://{d}" for d in c["domains"])
    extra = "DJANGO_SQLITE_PATH=/data/db.sqlite3\n" if c["runtime"] == "docker" and c.get("database") == "sqlite" else ""
    return f"""# Copy to {c['app_root']}/.env on the server. Never commit the real file.
DJANGO_SETTINGS_MODULE={c['settings']}
DJANGO_SECRET_KEY=CHANGE_ME_SECRET
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS={",".join(c['domains'])}
DJANGO_CSRF_TRUSTED_ORIGINS={origins}
{extra}"""


def health_check(c, on_fail):
    return f"""code=$(curl -s -o /dev/null -w "%{{http_code}}" -H "Host: $HOST" "http://127.0.0.1:$PORT/" || echo 000)
if [ "$code" -ge 500 ] || [ "$code" = "000" ]; then
    echo "!! App answered HTTP $code."
    {on_fail}
    exit 1
fi
echo "OK: $SERVICE is running (HTTP $code). Live at https://$HOST"
"""


def redeploy_systemd(c, p):
    return f"""#!/usr/bin/env bash
# Update {c['name']} on the server: bash {p['deploy_dir']}/redeploy.sh
set -euo pipefail

APP_ROOT="{c['app_root']}"
SERVICE="{c['name']}"
PORT="{c['port']}"
HOST="{c['domains'][0]}"

cd "$APP_ROOT/app"
echo "==> Pulling {c['branch']}"
git pull --ff-only origin {c['branch']}

echo "==> Installing requirements"
"$APP_ROOT/venv/bin/pip" install -q -r "{p['req']}"

echo "==> Migrating and collecting static files"
cd "{p['django']}"
set -a; . "$APP_ROOT/.env"; set +a
"$APP_ROOT/venv/bin/python" manage.py migrate --noinput
"$APP_ROOT/venv/bin/python" manage.py collectstatic --noinput

echo "==> Restarting $SERVICE"
sudo systemctl restart "$SERVICE"
sleep 3

if ! systemctl is-active --quiet "$SERVICE"; then
    echo "!! $SERVICE failed to start. Last log lines:"
    sudo journalctl -u "$SERVICE" -n 30 --no-pager
    exit 1
fi

""" + health_check(c, 'echo "Check: sudo journalctl -u $SERVICE -n 50 --no-pager"')


def compose_cmd(c, p):
    return f'docker compose -f "{p["deploy_dir"]}/compose.yaml" -p "{c["name"]}"'


def redeploy_docker(c, p):
    dc = compose_cmd(c, p)
    return f"""#!/usr/bin/env bash
# Update {c['name']} on the server: bash {p['deploy_dir']}/redeploy.sh
# Rebuilds the image; the container runs migrate and collectstatic as it starts.
set -euo pipefail

APP_ROOT="{c['app_root']}"
SERVICE="{c['name']}"
PORT="{c['port']}"
HOST="{c['domains'][0]}"

cd "$APP_ROOT/app"
echo "==> Pulling {c['branch']}"
git pull --ff-only origin {c['branch']}

echo "==> Building and restarting $SERVICE"
{dc} up -d --build
sleep 8

if ! {dc} ps --status running --quiet | grep -q .; then
    echo "!! $SERVICE isn't running. Last log lines:"
    {dc} logs --tail 40
    exit 1
fi

""" + health_check(c, f"{dc} logs --tail 40")


def dockerfile(c):
    dj = "" if c["django_dir"] in ("", ".") else c["django_dir"]
    return f"""# Image for {c['name']}. Built from the repository root by compose.yaml.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1 \\
    PIP_NO_CACHE_DIR=1

# a fixed, unprivileged user (uid 1000) owns the app; the server gives it the static, media and data folders
RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY {c['requirements']} /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt gunicorn

COPY --chown=app:app . /app
RUN chmod +x /app/{c['out_rel']}/docker-entrypoint.sh

USER app
WORKDIR {join('/app', dj)}
EXPOSE 8000
ENTRYPOINT ["/app/{c['out_rel']}/docker-entrypoint.sh"]
CMD ["gunicorn", "{c['wsgi']}:application", "--bind", "0.0.0.0:8000", "--workers", "{c['workers']}", "--timeout", "60", "--access-logfile", "-"]
"""


ENTRYPOINT = """#!/bin/sh
# Runs before Gunicorn each time the container starts.
set -e
python manage.py migrate --noinput
python manage.py collectstatic --noinput
exec "$@"
"""

DOCKERIGNORE = """# Kept out of the image (Docker reads this file because it sits next to the Dockerfile)
.git
.env
.env.*
venv/
.venv/
env/
__pycache__/
*.pyc
db.sqlite3
*.sqlite3
media/
staticfiles/
node_modules/
"""


def compose_file(c, p):
    up = "/".join([".."] * len(c["out_rel"].split("/")))
    vols = [f"{c['app_root']}/static:{join(p['c_django'], c['static_dir'] or 'staticfiles')}"]
    if c.get("media_dir"):
        vols.append(f"{c['app_root']}/media:{join(p['c_django'], c['media_dir'])}")
    if c.get("database") == "sqlite":
        vols.append(f"{c['app_root']}/data:/data")
    mem = f"    mem_limit: {c['memory'].lower()}\n" if c.get("memory") else ""
    return f"""# {c['name']} (generated by django-vps-deploy). Run from the server:
#   {compose_cmd(c, p)} up -d --build
name: {c['name']}

services:
  web:
    build:
      context: {up}
      dockerfile: {c['out_rel']}/Dockerfile
    image: {c['name']}:latest
    restart: unless-stopped
    env_file: {c['app_root']}/.env
    ports:
      - "127.0.0.1:{c['port']}:8000"   # only the web server on this machine can reach it
    volumes:
""" + "".join(f"      - {v}\n" for v in vols) + mem


def server_check(c, p):
    primary = c["domains"][0]
    other = "nginx" if c["proxy"] == "caddy" else "caddy"
    return f"""#!/usr/bin/env bash
# Run on the server before the first deploy of {c['name']}. It only reads; it changes nothing.
#   bash server-check.sh
set -u
NAME="{c['name']}"
PORT="{c['port']}"
DOMAIN="{primary}"
APP_ROOT="{c['app_root']}"
problems=0

echo "== Apps already registered on this server ({REGISTRY})"
if [ -f {REGISTRY} ]; then cat {REGISTRY}; else echo "(none yet)"; fi

echo
echo "== Ports in use on 127.0.0.1"
ss -ltn | awk 'NR>1 {{print $4}}' | grep -E '^(127\\.0\\.0\\.1|\\[::1\\]):' | sort -u || true

if ss -ltn | grep -q ":$PORT "; then
    echo "!! Port $PORT is already in use: generate again with another --port"; problems=1
fi
if systemctl list-unit-files "$NAME.service" 2>/dev/null | grep -q "$NAME.service"; then
    echo "!! A systemd service called $NAME already exists"; problems=1
fi
if command -v docker >/dev/null 2>&1 && docker compose ls 2>/dev/null | awk '{{print $1}}' | grep -qx "$NAME"; then
    echo "!! A Docker Compose project called $NAME already exists"; problems=1
fi
if [ -f /etc/caddy/Caddyfile ] && grep -q "$DOMAIN" /etc/caddy/Caddyfile; then
    echo "!! $DOMAIN is already in /etc/caddy/Caddyfile"; problems=1
fi
if grep -rqs "server_name.*$DOMAIN" /etc/nginx/sites-enabled/; then
    echo "!! $DOMAIN is already in an Nginx site"; problems=1
fi
if [ -d "$APP_ROOT" ] && [ -n "$(ls -A "$APP_ROOT" 2>/dev/null)" ]; then
    echo "!! $APP_ROOT already exists and isn't empty"; problems=1
fi
if systemctl is-active --quiet {other} 2>/dev/null; then
    echo "!! {other.capitalize()} is running here. Only one web server can use ports 80 and 443:"
    echo "   generate with --proxy {other} to match, or move the other sites first."; problems=1
fi

for p in $(seq 8001 8099); do
    ss -ltn | grep -q ":$p " || {{ echo "Next free port from 8001: $p"; break; }}
done

if [ "$problems" -eq 0 ]; then echo "OK: $NAME can use port $PORT, $DOMAIN and $APP_ROOT"; fi
exit "$problems"
"""


def settings_snippet(c):
    sqlite = ""
    if c["runtime"] == "docker" and c.get("database") == "sqlite":
        sqlite = """
# In Docker the database must live in the mounted /data folder, or it's lost on every rebuild
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": os.environ.get("DJANGO_SQLITE_PATH", BASE_DIR / "db.sqlite3")}}
"""
    proxy = "Caddy" if c["proxy"] == "caddy" else "Nginx"
    return f"""# Production-ready settings for {c['name']}. Merge into {c['settings_file']}
# (replace the existing lines with the same names). Needs: import os, from pathlib import Path.
import os
from django.core.exceptions import ImproperlyConfigured

DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=1 for local development).")

ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# {proxy} terminates HTTPS and tells Django with this header
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

STATIC_URL = "{url_prefix(c['static_url'])}"
STATIC_ROOT = BASE_DIR / "{c.get('static_dir') or 'staticfiles'}"
{sqlite}"""


# ------------------------------------------------------------------ DEPLOY.md
def deploy_md(c, p):
    name, primary, ar, dd = c["name"], c["domains"][0], c["app_root"], p["deploy_dir"]
    secret_cmd = "python3 -c 'import secrets; print(secrets.token_urlsafe(50))'"
    docker = c["runtime"] == "docker"
    dc = compose_cmd(c, p)
    stack = ("Docker Compose" if docker else "Gunicorn under systemd") + " behind " + \
        ("Caddy (automatic HTTPS)" if c["proxy"] == "caddy" else "Nginx (HTTPS with certbot)")
    sqlite_note = (f"""3. The project uses SQLite. In Docker the database must live in a mounted folder, or it's lost on every
   rebuild: merge the `DATABASES` lines from `settings_snippet.py` into `{c['settings_file']}`, then commit and push.
   The database then lives in `{ar}/data` on the server.
""" if docker and c.get("database") == "sqlite" else "")
    s = [f"""# Deploying {name} to {primary}

Generated by django-vps-deploy: {stack}. Values: service `{name}`, port `{c['port']}`, user `{c['user']}`,
app root `{ar}`, branch `{c['branch']}`.

Run the server commands **one line at a time** over SSH as `{c['user']}` (with sudo rights).

## 0. Before you start (on your computer)

1. Point DNS for {", ".join(c['domains'])} at the server's IP (an A record). The HTTPS certificate needs this.
2. Commit this `{c['out_rel']}/` folder and push to `{c['branch']}`. It holds no secrets.
{sqlite_note}
## 1. Check the server has room for this app

Copy `server-check.sh` to the server, or run it from a checkout. It changes nothing; it lists the apps already
there and stops you if the port, service name, domain or folder is taken:

```bash
curl -fsSL -o /tmp/server-check.sh {c.get('raw_url') or '<raw URL of ' + c['out_rel'] + '/server-check.sh>'}
bash /tmp/server-check.sh
```
No raw URL (private repo)? Paste the script's contents into `nano /tmp/server-check.sh` instead, or clone first
(step 2) and run `bash {dd}/server-check.sh`.
"""]
    if docker:
        s.append(f"""
## 2. Install Docker and get the code

If `docker compose version` doesn't print a version, install Docker Engine with the official steps for Ubuntu:
https://docs.docker.com/engine/install/ubuntu/ then let your user run it (log out and back in afterwards):

```bash
sudo usermod -aG docker {c['user']}
```

```bash
sudo apt-get update && sudo apt-get install -y git curl
sudo mkdir -p {ar}
sudo chown {c['user']}:{c['user']} {ar}
git clone --branch {c['branch']} {c['repo']} {ar}/app
mkdir -p {ar}/static {ar}/media{' ' + ar + '/data' if c.get('database') == 'sqlite' else ''}
sudo chown -R 1000:1000 {ar}/static {ar}/media{' ' + ar + '/data' if c.get('database') == 'sqlite' else ''}
```
The container runs as user 1000, so it needs to own the folders it writes to. The web server only reads them.
""")
    else:
        s.append(f"""
## 2. Get the code and a virtual environment

```bash
sudo apt-get update && sudo apt-get install -y python3-venv git curl
sudo mkdir -p {ar}
sudo chown {c['user']}:{c['user']} {ar}
git clone --branch {c['branch']} {c['repo']} {ar}/app
python3 -m venv {ar}/venv
{ar}/venv/bin/pip install -r {p['req']}
{ar}/venv/bin/pip install gunicorn
```
""")
    s.append("""
Private repo? `git clone` will ask for credentials. Use a GitHub deploy key or a fine-grained token
with read access to this one repo; never paste a token into a command that ends up in shell history.
""")
    s.append(f"""
## 3. Create the environment file

```bash
cp {dd}/env.example {ar}/.env
sed -i "s|CHANGE_ME_SECRET|$({secret_cmd})|" {ar}/.env
chmod 600 {ar}/.env
cat {ar}/.env
```
Check `DJANGO_SECRET_KEY` is now a long random value. Add any other variables your app needs
(database password, email settings) with `nano {ar}/.env`.
""")
    if docker:
        sq = ""
        s.append(f"""
## 4. Build and start the container
{sq}
```bash
{dc} up -d --build
{dc} ps
curl -s -o /dev/null -w "%{{http_code}}\\n" -H "Host: {primary}" http://127.0.0.1:{c['port']}/
{dc} exec web python manage.py createsuperuser
{dc} exec web python manage.py check --deploy
```
The container runs `migrate` and `collectstatic` each time it starts. Expect a code like 200 or 302; a 400 means
the domain isn't in `DJANGO_ALLOWED_HOSTS`. `check --deploy` lists remaining production warnings; **W008**
(SSL redirect, done by the web server) and **W004** (HSTS, turn on later) are expected.
""")
    else:
        s.append(f"""
## 4. Set up the database and static files

```bash
cd {p['django']}
set -a; . {ar}/.env; set +a
{ar}/venv/bin/python manage.py migrate
{ar}/venv/bin/python manage.py collectstatic --noinput
{ar}/venv/bin/python manage.py createsuperuser
{ar}/venv/bin/python manage.py check --deploy
```
`check --deploy` lists remaining production warnings. Most are fixed by `settings_snippet.py`.
Two are expected and safe to leave: **W008** (SECURE_SSL_REDIRECT), because the web server already redirects HTTP to
HTTPS, and **W004** (HSTS), which you can turn on later once HTTPS has been stable for a while.

## 5. Start Gunicorn under systemd

```bash
sudo cp {dd}/{name}.service /etc/systemd/system/{name}.service
sudo systemctl daemon-reload
sudo systemctl enable --now {name}
systemctl status {name} --no-pager
curl -s -o /dev/null -w "%{{http_code}}\\n" -H "Host: {primary}" http://127.0.0.1:{c['port']}/
```
Expect `active (running)` and a code like 200 or 302. A 400 means the domain isn't in `DJANGO_ALLOWED_HOSTS`.
""")
    step = 5 if docker else 6
    if c["proxy"] == "caddy":
        s.append(f"""
## {step}. Add the site to Caddy

Caddy not installed yet? Follow https://caddyserver.com/docs/install (Ubuntu), then come back.

```bash
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak.$(date +%Y%m%d%H%M)
sudo tee -a /etc/caddy/Caddyfile < {dd}/Caddyfile.{name} > /dev/null
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
If `validate` fails, restore the backup (`sudo cp /etc/caddy/Caddyfile.bak.* /etc/caddy/Caddyfile`, newest one)
before reloading. Then open https://{primary}. The first visit can take a few seconds while Caddy gets the certificate.
""")
    else:
        certbot = " ".join(f"-d {d}" for d in c["domains"])
        s.append(f"""
## {step}. Add the site to Nginx and turn on HTTPS

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo cp {dd}/nginx.{name}.conf /etc/nginx/sites-available/{name}
sudo ln -s /etc/nginx/sites-available/{name} /etc/nginx/sites-enabled/{name}
sudo nginx -t
sudo systemctl reload nginx
sudo certbot --nginx {certbot}
```
`nginx -t` checks every site before anything changes. If it fails, take this site out again
(`sudo rm /etc/nginx/sites-enabled/{name}`) and the other sites keep running. certbot gets the certificate, adds
HTTPS and the HTTP-to-HTTPS redirect to this site's file, and renews it automatically.
Then open https://{primary}.
""")
    s.append(f"""
## {step + 1}. Register the app on this server

So the next deploy on this server can see what's taken:
```bash
[ -f {REGISTRY} ] || printf "name\\tport\\tdomains\\tapp_root\\tstack\\n" | sudo tee {REGISTRY} > /dev/null
printf "{name}\\t{c['port']}\\t{','.join(c['domains'])}\\t{ar}\\t{c['runtime']}+{c['proxy']}\\n" | sudo tee -a {REGISTRY} > /dev/null
```

## Updating later

Push to `{c['branch']}` from your computer, then on the server:
```bash
bash {dd}/redeploy.sh
```
""")
    if docker:
        s.append(f"""
## Rolling back

```bash
cd {ar}/app
git log --oneline -5
git checkout <previous-commit>
{dc} up -d --build
```
Then `git checkout {c['branch']}` once the fix is pushed. Migrations are not undone automatically.

## Troubleshooting

| Symptom | Check |
|---|---|
| Container keeps restarting | `{dc} logs --tail 50` |
| 502 Bad Gateway | The container isn't up (`{dc} ps`), or the port differs from {c['port']} |
| 400 Bad Request | Domain missing from `DJANGO_ALLOWED_HOSTS` in `{ar}/.env`, then `{dc} up -d` |
| "CSRF verification failed" on forms | `DJANGO_CSRF_TRUSTED_ORIGINS` and `SECURE_PROXY_SSL_HEADER` (see settings_snippet.py) |
| No CSS / images | `{ar}/static` exists, is owned by 1000:1000, and the web server's static path points there |
| Permission denied in the logs | `sudo chown -R 1000:1000 {ar}/static {ar}/media` |
| Certificate errors | DNS points at this server, and ports 80 and 443 are open (`sudo ufw status`) |
""")
    else:
        s.append(f"""
## Rolling back

```bash
cd {ar}/app
git log --oneline -5
git checkout <previous-commit>
sudo systemctl restart {name}
```
Then `git checkout {c['branch']}` once the fix is pushed. Migrations are not undone automatically.

## Troubleshooting

| Symptom | Check |
|---|---|
| Service won't start | `sudo journalctl -u {name} -n 50 --no-pager` |
| 502 Bad Gateway | Gunicorn isn't listening: `systemctl status {name}`, and the port in both files matches ({c['port']}) |
| 400 Bad Request | Domain missing from `DJANGO_ALLOWED_HOSTS` in `{ar}/.env`, then restart |
| "CSRF verification failed" on forms | `DJANGO_CSRF_TRUSTED_ORIGINS` and `SECURE_PROXY_SSL_HEADER` (see settings_snippet.py) |
| No CSS / images | `collectstatic` ran, and the static path in the web server's config matches STATIC_ROOT |""" + (
            f"\n| 403 on static files (Nginx) | Nginx runs as www-data and needs to read `{p['static']}`: `namei -l {p['static']}` shows which folder blocks it |"
            if c["proxy"] == "nginx" else "") + """
| Certificate errors | DNS points at this server, and ports 80 and 443 are open (`sudo ufw status`) |
""")
    return "".join(s)


def build(c: dict) -> dict:
    p = paths(c)
    files = {"env.example": env_file(c), "settings_snippet.py": settings_snippet(c), "server-check.sh": server_check(c, p)}
    if c["runtime"] == "docker":
        files.update({"Dockerfile": dockerfile(c), "Dockerfile.dockerignore": DOCKERIGNORE,
                      "docker-entrypoint.sh": ENTRYPOINT, "compose.yaml": compose_file(c, p),
                      "redeploy.sh": redeploy_docker(c, p)})
    else:
        files.update({f"{c['name']}.service": unit_file(c, p), "redeploy.sh": redeploy_systemd(c, p)})
    if c["proxy"] == "nginx":
        files[f"nginx.{c['name']}.conf"] = nginx_file(c, p)
    else:
        files[f"Caddyfile.{c['name']}"] = caddy_file(c, p)
    files["DEPLOY.md"] = deploy_md(c, p)
    return files


# ------------------------------------------------------------------ one app
def raw_url(repo: str, branch: str, out_rel: str):
    m = re.match(r"https://github\.com/([^/]+)/([^/]+?)(\.git)?/?$", repo)
    return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{branch}/{out_rel}/server-check.sh" if m else ""


def make_config(project: Path, a: dict, allow_blockers=False):
    """Validate one app's options and return (config, errors, preflight)."""
    errors = []
    name, user, port = a.get("name", ""), a.get("user", ""), a.get("port", 8001)
    if not NAME_RX.match(name or ""):
        errors.append("--name must be 2-41 chars: lowercase letters, digits, hyphens, starting with a letter.")
    if user == "root":
        errors.append("Don't run the app as root. Create a user: sudo adduser deploy && sudo usermod -aG sudo deploy")
    if not user:
        errors.append("--user is required.")
    if not isinstance(port, int) or not 1024 < port < 65536:
        errors.append("--port must be between 1025 and 65535.")
    if not a.get("repo"):
        errors.append("--repo is required.")
    if a.get("runtime", "systemd") not in ("systemd", "docker"):
        errors.append("--runtime must be systemd or docker.")
    if a.get("proxy", "caddy") not in ("caddy", "nginx"):
        errors.append("--proxy must be caddy or nginx.")
    if a.get("memory") and not MEMORY_RX.match(a["memory"]):
        errors.append("--memory must look like 512M or 1G.")
    domains = [d.strip().lower() for d in str(a.get("domain", "")).split(",") if d.strip()]
    if not domains or any(not DOMAIN_RX.match(d) for d in domains):
        errors.append("--domain must be one or more domain names like example.com,www.example.com")
    if not (project / "manage.py").exists() and not list(project.glob("*/manage.py")):
        pass   # preflight reports this
    pf = preflight(project)
    det = pf.get("detected", {})
    if pf.get("blockers") and not allow_blockers:
        errors.append("Preflight found blockers; fix them first (or pass --allow-blockers): " + " | ".join(pf["blockers"]))
    for key in ("wsgi_module", "settings_module"):
        if not det.get(key):
            errors.append(f"Could not detect {key}.")
    if errors:
        return None, errors, pf
    out = Path(a["out"]).resolve() if a.get("out") else project / "deploy"
    try:
        out_rel = out.relative_to(project).as_posix()
    except ValueError:
        out_rel = "deploy"
    cfg = {
        "name": name, "domains": domains, "repo": a["repo"], "user": user, "port": port,
        "branch": a.get("branch", "main"), "app_root": (a.get("app_root") or f"/var/www/{name}").rstrip("/"),
        "workers": a.get("workers", 3), "runtime": a.get("runtime", "systemd"), "proxy": a.get("proxy", "caddy"),
        "memory": a.get("memory"), "django_dir": det.get("django_dir", "."),
        "wsgi": det["wsgi_module"], "settings": det["settings_module"],
        "settings_file": det.get("settings_file", "settings.py"),
        "requirements": det.get("requirements", "requirements.txt"),
        "static_url": det.get("static_url", "/static/"),
        "static_dir": a.get("static_dir") or det.get("static_root_rel") or "staticfiles",
        "media_url": det.get("media_url", "/media/"),
        "media_dir": a.get("media_dir") or det.get("media_root_rel"),
        "database": det.get("database"), "out_rel": out_rel, "out": str(out),
    }
    cfg["raw_url"] = raw_url(cfg["repo"], cfg["branch"], out_rel)
    return cfg, [], pf


def write_files(cfg: dict) -> list:
    out = Path(cfg["out"])
    files = build(cfg)
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        p = out / name
        with p.open("w", encoding="utf-8", newline="\n") as fh:  # LF endings even on Windows (3.9-safe)
            fh.write(content)
        if name.endswith(".sh"):
            p.chmod(0o755)
    return sorted(files)


# ------------------------------------------------------------------ several apps
def clashes(cfgs: list) -> list:
    errs = []
    for key, label in (("name", "service name"), ("port", "port"), ("app_root", "app folder")):
        seen = {}
        for c in cfgs:
            if c[key] in seen:
                errs.append(f"{seen[c[key]]} and {c['name']} use the same {label}: {c[key]}")
            seen[c[key]] = c["name"]
    dom = {}
    for c in cfgs:
        for d in c["domains"]:
            if d in dom:
                errs.append(f"{dom[d]} and {c['name']} both use the domain {d}")
            dom[d] = c["name"]
    if len({c["proxy"] for c in cfgs}) > 1:
        errs.append("All apps on one server need the same --proxy: only one web server can use ports 80 and 443.")
    return errs


def server_doc(cfgs: list) -> str:
    rows = "\n".join(f"| {c['name']} | {', '.join(c['domains'])} | {c['port']} | {c['runtime']} | {c['app_root']} | "
                     f"`{c['app_root']}/app/{c['out_rel']}/DEPLOY.md` |" for c in sorted(cfgs, key=lambda c: c["port"]))
    systemd = [c["name"] for c in cfgs if c["runtime"] == "systemd"]
    docker = [c for c in cfgs if c["runtime"] == "docker"]
    proxy = cfgs[0]["proxy"]
    status = []
    if systemd:
        status.append(f"systemctl status {' '.join(systemd)} --no-pager")
    if docker:
        status.append("docker compose ls")
    status.append("ss -ltn | grep 127.0.0.1")
    status.append("sudo caddy validate --config /etc/caddy/Caddyfile" if proxy == "caddy" else "sudo nginx -t")
    redeploys = "\n".join(f"bash {c['app_root']}/app/{c['out_rel']}/redeploy.sh   # {c['name']}" for c in cfgs)
    mem = [c for c in cfgs if c.get("memory")]
    return f"""# Server overview

{len(cfgs)} apps behind {'Caddy' if proxy == 'caddy' else 'Nginx'}, generated together by django-vps-deploy, so names,
ports, domains and folders were checked not to clash.

| App | Domains | Port | Runs with | Folder | Guide |
|---|---|---|---|---|---|
{rows}

Deploy them one at a time, following each app's DEPLOY.md. Each guide's last step adds the app to `{REGISTRY}`.

## Health of the whole server

```bash
{chr(10).join(status)}
free -h
```

## Update every app

```bash
{redeploys}
```
""" + (f"""
## Memory limits

{', '.join(f"{c['name']} {c['memory']}" for c in mem)}: an app that goes over its limit is restarted instead of slowing the
others down. Check use with `systemd-cgtop` (systemd) or `docker stats --no-stream` (Docker).
""" if mem else """
## Memory

No memory limits were set. On a small server, pass `--memory 512M` (or `"memory": "512M"` in apps.json) so one
app can't starve the others; check use with `free -h`, `systemd-cgtop` or `docker stats --no-stream`.
""")


def run_config(path: Path, server_md: str | None, allow_blockers: bool) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    cfgs, errors, warnings = [], [], {}
    for i, app in enumerate(data.get("apps", [])):
        a = {**defaults, **app}
        project = (path.parent / a.get("project", ".")).resolve()
        if a.get("out"):
            a["out"] = str((path.parent / a["out"]).resolve())
        cfg, errs, pf = make_config(project, a, allow_blockers)
        label = a.get("name") or f"app {i + 1}"
        errors += [f"{label}: {e}" for e in errs]
        if cfg:
            cfgs.append(cfg)
            warnings[label] = pf.get("warnings", [])
    if not data.get("apps"):
        errors.append("apps.json has no apps.")
    errors += clashes(cfgs) if not errors else []
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    written = {c["name"]: {"out": c["out"], "files": write_files(c)} for c in cfgs}
    doc = Path(server_md).resolve() if server_md else path.parent / "SERVER.md"
    with doc.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(server_doc(cfgs))
    print(json.dumps({"ok": True, "apps": written, "server_doc": str(doc), "warnings": warnings}, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate Gunicorn deployment files (systemd or Docker, Caddy or Nginx)")
    ap.add_argument("project", nargs="?")
    ap.add_argument("--config", help="apps.json describing several apps for one server")
    ap.add_argument("--server-doc", default=None, help="with --config: where to write SERVER.md")
    ap.add_argument("--name", help="service name: lowercase letters, digits, hyphens")
    ap.add_argument("--domain", help="domain(s), comma-separated; first is primary")
    ap.add_argument("--repo", help="git URL the server clones")
    ap.add_argument("--user", help="Linux user the app runs as (the one you SSH in with)")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--app-root", default=None)
    ap.add_argument("--runtime", choices=["systemd", "docker"], default="systemd")
    ap.add_argument("--proxy", choices=["caddy", "nginx"], default="caddy")
    ap.add_argument("--memory", default=None, help="memory limit for the app, e.g. 512M")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--static-dir", default=None)
    ap.add_argument("--media-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--allow-blockers", action="store_true", help="generate even if preflight found blockers")
    a = ap.parse_args(argv)
    if a.config:
        return run_config(Path(a.config), a.server_doc, a.allow_blockers)
    if not a.project:
        print(json.dumps({"ok": False, "errors": ["Give a project folder, or --config apps.json"]}, indent=2))
        return 1
    project = Path(a.project).resolve()
    opts = {"name": a.name, "domain": a.domain or "", "repo": a.repo, "user": a.user, "port": a.port,
            "branch": a.branch, "app_root": a.app_root, "runtime": a.runtime, "proxy": a.proxy, "memory": a.memory,
            "workers": a.workers, "static_dir": a.static_dir, "media_dir": a.media_dir, "out": a.out}
    cfg, errors, pf = make_config(project, opts, a.allow_blockers)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1
    files = write_files(cfg)
    print(json.dumps({"ok": True, "out": cfg["out"], "files": files, "warnings": pf.get("warnings", []),
                      "config": cfg}, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
