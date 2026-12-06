#!/usr/bin/env python3
"""Generate deployment files for a Django project on an Ubuntu VPS (Gunicorn + systemd + Caddy).

Writes into OUT (default PROJECT/deploy):
  <name>.service       systemd unit running Gunicorn on 127.0.0.1:<port>
  Caddyfile.<name>     site block: HTTPS, static/media files, reverse proxy
  env.example          environment variables the app reads (no real secrets)
  redeploy.sh          pull, install, migrate, collectstatic, restart, health check
  settings_snippet.py  production settings to add if preflight reported them missing
  DEPLOY.md            first-deploy commands with every value filled in

Nothing is sent to the server: the files are committed to the repo and used from the checkout there.

Usage:
    python generate.py PROJECT_DIR --name myapp --domain example.com --repo https://github.com/u/r.git
                       --user deploy [--port 8001] [--branch main] [--app-root /var/www/myapp]
                       [--workers 3] [--static-dir staticfiles] [--media-dir media] [--out DIR]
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


def preflight(project: Path) -> dict:
    out = subprocess.run([sys.executable, str(HERE / "preflight.py"), str(project)],
                         capture_output=True, text=True, encoding="utf-8")
    return json.loads(out.stdout)


def url_prefix(u: str) -> str:
    u = "/" + u.strip("/") + "/"
    return u


def build(cfg: dict) -> dict:
    c = cfg
    django_path = f"{c['app_root']}/app" + ("" if c["django_dir"] in ("", ".") else f"/{c['django_dir']}")
    req_path = f"{c['app_root']}/app/{c['requirements']}"
    domains = ", ".join(c["domains"])
    primary = c["domains"][0]
    files = {}

    files[f"{c['name']}.service"] = f"""[Unit]
Description=Gunicorn for {c['name']} ({primary})
After=network.target

[Service]
User={c['user']}
Group={c['user']}
WorkingDirectory={django_path}
EnvironmentFile={c['app_root']}/.env
ExecStart={c['app_root']}/venv/bin/gunicorn {c['wsgi']}:application \\
    --bind 127.0.0.1:{c['port']} \\
    --workers {c['workers']} \\
    --timeout 60 \\
    --access-logfile - \\
    --error-logfile -
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
"""

    static_block = ""
    if c.get("static_dir"):
        static_block += f"""
    handle_path {url_prefix(c['static_url'])}* {{
        root * {django_path}/{c['static_dir']}
        file_server
    }}
"""
    if c.get("media_dir"):
        static_block += f"""
    handle_path {url_prefix(c['media_url'])}* {{
        root * {django_path}/{c['media_dir']}
        file_server
    }}
"""
    files[f"Caddyfile.{c['name']}"] = f"""
# --- {c['name']} (added by django-vps-deploy) ---
{domains} {{
    encode gzip zstd
{static_block}
    handle {{
        reverse_proxy 127.0.0.1:{c['port']}
    }}
}}
# --- end {c['name']} ---
"""

    origins = ",".join(f"https://{d}" for d in c["domains"])
    files["env.example"] = f"""# Copy to {c['app_root']}/.env on the server. Never commit the real file.
DJANGO_SETTINGS_MODULE={c['settings']}
DJANGO_SECRET_KEY=CHANGE_ME_SECRET
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS={",".join(c['domains'])}
DJANGO_CSRF_TRUSTED_ORIGINS={origins}
"""

    files["redeploy.sh"] = f"""#!/usr/bin/env bash
# Update {c['name']} on the server: bash {c['app_root']}/app/{c['out_rel']}/redeploy.sh
set -euo pipefail

APP_ROOT="{c['app_root']}"
SERVICE="{c['name']}"
PORT="{c['port']}"
HOST="{primary}"

cd "$APP_ROOT/app"
echo "==> Pulling {c['branch']}"
git pull --ff-only origin {c['branch']}

echo "==> Installing requirements"
"$APP_ROOT/venv/bin/pip" install -q -r "{req_path}"

echo "==> Migrating and collecting static files"
cd "{django_path}"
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

code=$(curl -s -o /dev/null -w "%{{http_code}}" -H "Host: $HOST" "http://127.0.0.1:$PORT/" || echo 000)
if [ "$code" -ge 500 ] || [ "$code" = "000" ]; then
    echo "!! App answered HTTP $code. Check: sudo journalctl -u $SERVICE -n 50 --no-pager"
    exit 1
fi
echo "OK: $SERVICE is running (HTTP $code). Live at https://$HOST"
"""

    files["settings_snippet.py"] = f"""# Production-ready settings for {c['name']}. Merge into {c['settings_file']}
# (replace the existing lines with the same names). Needs: import os, from pathlib import Path.
import os
from django.core.exceptions import ImproperlyConfigured

DEBUG = os.environ.get("DJANGO_DEBUG", "") == "1"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=1 for local development).")

ALLOWED_HOSTS = [h for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Caddy terminates HTTPS and tells Django with this header
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

STATIC_URL = "{url_prefix(c['static_url'])}"
STATIC_ROOT = BASE_DIR / "{c.get('static_dir') or 'staticfiles'}"
"""

    secret_cmd = "python3 -c 'import secrets; print(secrets.token_urlsafe(50))'"
    deploy_dir = f"{c['app_root']}/app/{c['out_rel']}"
    files["DEPLOY.md"] = f"""# Deploying {c['name']} to {primary}

Generated by django-vps-deploy. Values: service `{c['name']}`, port `{c['port']}`, user `{c['user']}`,
app root `{c['app_root']}`, branch `{c['branch']}`.

Run the server commands **one line at a time** over SSH as `{c['user']}` (with sudo rights).

## 0. Before you start (on your computer)

1. Point DNS for {", ".join(c['domains'])} at the server's IP (an A record). Caddy needs this to get the HTTPS certificate.
2. Commit this `{c['out_rel']}/` folder and push to `{c['branch']}`. It holds no secrets.

## 1. Check the port and domain are free (server)

```bash
ss -ltn | grep -q ':{c['port']} ' && echo "PORT {c['port']} IS TAKEN: pick another --port" || echo "port {c['port']} free"
grep -n "{primary}" /etc/caddy/Caddyfile && echo "DOMAIN ALREADY IN CADDYFILE" || echo "domain not configured yet"
systemctl list-units --all | grep -q "{c['name']}.service" && echo "SERVICE NAME TAKEN" || echo "service name free"
```

## 2. Get the code and a virtual environment

```bash
sudo apt-get update && sudo apt-get install -y python3-venv git curl
sudo mkdir -p {c['app_root']}
sudo chown {c['user']}:{c['user']} {c['app_root']}
git clone --branch {c['branch']} {c['repo']} {c['app_root']}/app
python3 -m venv {c['app_root']}/venv
{c['app_root']}/venv/bin/pip install -r {req_path}
{c['app_root']}/venv/bin/pip install gunicorn
```

Private repo? `git clone` will ask for credentials. Use a GitHub deploy key or a fine-grained token
with read access to this one repo; never paste a token into a command that ends up in shell history.

## 3. Create the environment file

```bash
cp {deploy_dir}/env.example {c['app_root']}/.env
sed -i "s|CHANGE_ME_SECRET|$({secret_cmd})|" {c['app_root']}/.env
chmod 600 {c['app_root']}/.env
cat {c['app_root']}/.env
```
Check `DJANGO_SECRET_KEY` is now a long random value. Add any other variables your app needs
(database password, email settings) with `nano {c['app_root']}/.env`.

## 4. Set up the database and static files

```bash
cd {django_path}
set -a; . {c['app_root']}/.env; set +a
{c['app_root']}/venv/bin/python manage.py migrate
{c['app_root']}/venv/bin/python manage.py collectstatic --noinput
{c['app_root']}/venv/bin/python manage.py createsuperuser
{c['app_root']}/venv/bin/python manage.py check --deploy
```
`check --deploy` lists remaining production warnings. Most are fixed by `settings_snippet.py`.
Two are expected and safe to leave: **W008** (SECURE_SSL_REDIRECT), because Caddy already redirects HTTP to
HTTPS, and **W004** (HSTS), which you can turn on later once HTTPS has been stable for a while.

## 5. Start Gunicorn under systemd

```bash
sudo cp {deploy_dir}/{c['name']}.service /etc/systemd/system/{c['name']}.service
sudo systemctl daemon-reload
sudo systemctl enable --now {c['name']}
systemctl status {c['name']} --no-pager
curl -s -o /dev/null -w "%{{http_code}}\\n" -H "Host: {primary}" http://127.0.0.1:{c['port']}/
```
Expect `active (running)` and a code like 200 or 302. A 400 means the domain isn't in `DJANGO_ALLOWED_HOSTS`.

## 6. Add the site to Caddy

```bash
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak.$(date +%Y%m%d%H%M)
sudo tee -a /etc/caddy/Caddyfile < {deploy_dir}/Caddyfile.{c['name']} > /dev/null
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
If `validate` fails, restore the backup (`sudo cp /etc/caddy/Caddyfile.bak.* /etc/caddy/Caddyfile`, newest one)
before reloading. Then open https://{primary}. The first visit can take a few seconds while Caddy gets the certificate.

## Updating later

Push to `{c['branch']}` from your computer, then on the server:
```bash
bash {deploy_dir}/redeploy.sh
```

## Rolling back

```bash
cd {c['app_root']}/app
git log --oneline -5
git checkout <previous-commit>
sudo systemctl restart {c['name']}
```
Then `git checkout {c['branch']}` once the fix is pushed. Migrations are not undone automatically.

## Troubleshooting

| Symptom | Check |
|---|---|
| Service won't start | `sudo journalctl -u {c['name']} -n 50 --no-pager` |
| 502 Bad Gateway from Caddy | Gunicorn isn't listening: `systemctl status {c['name']}`, and the port in both files matches ({c['port']}) |
| 400 Bad Request | Domain missing from `DJANGO_ALLOWED_HOSTS` in `{c['app_root']}/.env`, then restart |
| "CSRF verification failed" on forms | `DJANGO_CSRF_TRUSTED_ORIGINS` and `SECURE_PROXY_SSL_HEADER` (see settings_snippet.py) |
| No CSS / images | `collectstatic` ran, and the `root` path in the Caddy block matches STATIC_ROOT |
| Certificate errors | DNS points at this server, and ports 80 and 443 are open (`sudo ufw status`) |
"""
    return files


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate Gunicorn/systemd/Caddy deployment files")
    ap.add_argument("project")
    ap.add_argument("--name", required=True, help="service name: lowercase letters, digits, hyphens")
    ap.add_argument("--domain", required=True, help="domain(s), comma-separated; first is primary")
    ap.add_argument("--repo", required=True, help="git URL the server clones")
    ap.add_argument("--user", required=True, help="Linux user the app runs as (the one you SSH in with)")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--app-root", default=None)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--static-dir", default=None)
    ap.add_argument("--media-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--allow-blockers", action="store_true",
                    help="generate even if preflight found blockers")
    a = ap.parse_args(argv)

    project = Path(a.project).resolve()
    errors = []
    if not NAME_RX.match(a.name):
        errors.append("--name must be 2-41 chars: lowercase letters, digits, hyphens, starting with a letter.")
    if a.user == "root":
        errors.append("Don't run the app as root. Create a user: sudo adduser deploy && sudo usermod -aG sudo deploy")
    if not 1024 < a.port < 65536:
        errors.append("--port must be between 1025 and 65535.")
    domains = [d.strip().lower() for d in a.domain.split(",") if d.strip()]
    if not domains or any(not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", d) for d in domains):
        errors.append("--domain must be one or more domain names like example.com,www.example.com")
    pf = preflight(project)
    det = pf.get("detected", {})
    if pf.get("blockers") and not a.allow_blockers:
        errors.append("Preflight found blockers; fix them first (or pass --allow-blockers): "
                      + " | ".join(pf["blockers"]))
    for key in ("wsgi_module", "settings_module"):
        if not det.get(key):
            errors.append(f"Could not detect {key}.")
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    out = Path(a.out).resolve() if a.out else project / "deploy"
    try:
        out_rel = out.relative_to(project).as_posix()
    except ValueError:
        out_rel = "deploy"
    cfg = {
        "name": a.name, "domains": domains, "repo": a.repo, "user": a.user, "port": a.port,
        "branch": a.branch, "app_root": (a.app_root or f"/var/www/{a.name}").rstrip("/"),
        "workers": a.workers, "django_dir": det.get("django_dir", "."),
        "wsgi": det["wsgi_module"], "settings": det["settings_module"],
        "settings_file": det.get("settings_file", "settings.py"),
        "requirements": det.get("requirements", "requirements.txt"),
        "static_url": det.get("static_url", "/static/"),
        "static_dir": a.static_dir or det.get("static_root_rel") or "staticfiles",
        "media_url": det.get("media_url", "/media/"),
        "media_dir": a.media_dir or det.get("media_root_rel"),
        "out_rel": out_rel,
    }
    files = build(cfg)
    out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        p = out / name
        with p.open("w", encoding="utf-8", newline="\n") as fh:  # LF endings even on Windows (3.9-safe)
            fh.write(content)
        if name.endswith(".sh"):
            p.chmod(0o755)
    print(json.dumps({"ok": True, "out": str(out), "files": sorted(files),
                      "warnings": pf.get("warnings", []), "config": cfg}, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # print UTF-8 even on a cp1252 Windows console
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
