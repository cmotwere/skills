---
name: django-vps-deploy
description: Deploy a Django project to an Ubuntu VPS with Gunicorn under systemd or Docker Compose, behind Caddy (automatic HTTPS) or Nginx with certbot. Checks the project is deploy-ready (DEBUG, SECRET_KEY, ALLOWED_HOSTS, STATIC_ROOT, CSRF and proxy settings, requirements), then generates the systemd unit or Dockerfile and compose file, the Caddy or Nginx site, env template, a server check, a one-command redeploy script with a health check, and a step-by-step DEPLOY.md with every value filled in. Built for shared servers, with several apps from one config, clash checks, memory limits and a server overview. Use when asked to deploy, host or put a Django app live on a VPS, DigitalOcean, Linode, Vultr or Hetzner server, or to set up Gunicorn, Caddy or redeploys.
---

# Django VPS deploy

This skill **prepares and explains. It never connects to a server.** It generates files that get
committed to the repo, and the person runs the server commands themselves over SSH. That keeps them in
control of a machine that may also host other apps.

Default stack: Ubuntu, Python venv, Gunicorn on `127.0.0.1:<port>` managed by systemd, Caddy in front for HTTPS
and static files. Alternatives: `--runtime docker` (Gunicorn in a container, port published on 127.0.0.1 only)
and `--proxy nginx` (Nginx with a Let's Encrypt certificate from certbot). Scripts need only the Python 3.9+
standard library. First time? Run `python scripts/selftest.py`, which should print 51/51 checks passed (fewer on
Windows without bash).

## 1. Preflight

```bash
python scripts/preflight.py path/to/repo
```

It finds `manage.py`, the settings and WSGI modules, and prints `blockers` (must fix) and `warnings`.
Tell the person what each blocker means in one line. Common ones:
- **DEBUG / SECRET_KEY / ALLOWED_HOSTS hard-coded**: offer to merge the matching lines from the
  `settings_snippet.py` that step 3 generates, or write them straight into settings now. Mention that
  local runs then need `DJANGO_DEBUG=1`.
- **STATIC_ROOT missing**: add `STATIC_ROOT = BASE_DIR / "staticfiles"` and git-ignore that folder.
- **requirements saved as UTF-16** (Windows PowerShell 5 `pip freeze >` does this): re-save as UTF-8.

Make changes only with the person's agreement, then run preflight again until `ok` is true.

## 2. Ask for the deployment values

Ask in one message, offering defaults:
- **Domain(s)**, e.g. `example.com,www.example.com`. DNS must point at the server.
- **Git repo URL** the server will clone, and the **branch** (default `main`).
- **Linux user** they SSH in as. The app runs as this user. Refuse `root` and suggest creating a user.
- **Service name**: short, lowercase, hyphens (e.g. `shop-web`). Must be unique on the server.
- **Port**: default `8001`. On a shared server it must differ from every other app's port.
  DEPLOY.md's first step runs `server-check.sh`, which lists the apps already there, checks the port, domain,
  service name and folder are free, and suggests the next free port.
- **systemd or Docker?** Default systemd (simplest, least memory). Offer Docker if they already use it, want the
  same image locally and on the server, or the server has a different Python than the app needs.
- **Caddy or Nginx?** Default Caddy (HTTPS with no extra steps). Use Nginx if the server already runs Nginx: only one
  web server can use ports 80 and 443, and `server-check.sh` stops the deploy if the other one is running.
- **Memory limit** (optional, e.g. `512M`): recommended on a small server with several apps.

## 3. Generate the files

```bash
python scripts/generate.py path/to/repo --name NAME --domain DOMAINS --repo URL --user USER \
       [--port 8001] [--branch main] [--app-root /var/www/NAME] \
       [--runtime systemd|docker] [--proxy caddy|nginx] [--memory 512M]
```

It writes `deploy/` in the repo: `env.example`, `redeploy.sh`, `server-check.sh`, `settings_snippet.py`,
`DEPLOY.md`, plus `NAME.service` (systemd) or `Dockerfile`, `compose.yaml`, `docker-entrypoint.sh` and
`Dockerfile.dockerignore` (Docker), and `Caddyfile.NAME` (Caddy) or `nginx.NAME.conf` (Nginx). None of these hold
secrets; the real `.env` is created on the server in DEPLOY.md step 3 with a freshly generated key. Have the person
commit and push `deploy/`.

**Several apps on one server:** write an `apps.json` and run `python scripts/generate.py --config apps.json`:

```json
{"defaults": {"user": "deploy", "proxy": "caddy", "memory": "512M"},
 "apps": [
   {"project": "../shop", "name": "shop-web", "domain": "shop.example.com", "repo": "https://github.com/me/shop.git", "port": 8001},
   {"project": "../blog", "name": "blog-web", "domain": "blog.example.com", "repo": "https://github.com/me/blog.git", "port": 8002, "runtime": "docker"}
 ]}
```

It refuses clashing names, ports, domains or folders, or a mix of Caddy and Nginx, generates each app's
`deploy/`, and writes `SERVER.md`: a table of every app, health commands for the whole server and one update command
per app.

Show them `DEPLOY.md` and walk through it section by section when they're ready. Point out:
- Run server commands **one line at a time**.
- The Caddy step **backs up the Caddyfile and runs `caddy validate` before reloading**; the Nginx step runs
  **`nginx -t` before reloading**. Either way a mistake can't take down the other sites on the server.
- The last step adds the app to `/var/www/APPS.tsv`, which the next app's `server-check.sh` reads.
- With Docker, the container runs `migrate` and `collectstatic` as it starts, static and media files live in the app
  folder on the host so the web server serves them, and a SQLite database must be moved to the mounted `data`
  folder (DEPLOY.md step 0 says how).
- After the first deploy, updates are one command: `bash /var/www/NAME/app/deploy/redeploy.sh`.

## 4. Help when something fails

Ask the person to paste the exact output. DEPLOY.md's troubleshooting table covers the common cases
(502 means Gunicorn isn't running or the ports don't match; 400 means the domain isn't in
`DJANGO_ALLOWED_HOSTS`; CSRF failures mean `DJANGO_CSRF_TRUSTED_ORIGINS` or `SECURE_PROXY_SSL_HEADER`
is missing; no CSS means collectstatic or the static path in the web server's config). The app's log is always the
first place to look: `sudo journalctl -u NAME -n 50 --no-pager`, or for Docker
`docker compose -f /var/www/NAME/app/deploy/compose.yaml -p NAME logs --tail 50`.

`references/notes.md` covers PostgreSQL, media uploads, several apps on one server, and firewall setup.

## Don'ts

- Don't ask for, or put, real secrets (keys, passwords, tokens) in generated files or in chat.
  The secret key is generated on the server.
- Don't suggest editing `/etc/caddy/Caddyfile` with a pasted block in nano. Use the `tee -a` step from
  the committed file, which avoids paste corruption.
- Don't suggest `chmod 777`, running Gunicorn as root, or turning off the firewall.
- Don't overwrite or reload another app's config. Every generated name includes the service name, and Docker
  projects run under their own project name (`-p NAME`).
- Don't suggest running Caddy and Nginx side by side on ports 80/443, or publishing a container port on 0.0.0.0.
