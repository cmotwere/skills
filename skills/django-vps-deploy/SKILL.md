---
name: django-vps-deploy
description: Deploy a Django project to an Ubuntu VPS with Gunicorn, systemd and Caddy (automatic HTTPS). Checks the project is deploy-ready (DEBUG, SECRET_KEY, ALLOWED_HOSTS, STATIC_ROOT, CSRF and proxy settings, requirements), then generates the systemd unit, Caddy site block, env template, a one-command redeploy script with a health check, and a step-by-step DEPLOY.md with every value filled in. Safe on a shared server with several apps. Use when asked to deploy, host or put a Django app live on a VPS, DigitalOcean, Linode, Vultr or Hetzner server, or to set up Gunicorn, Caddy or redeploys.
---

# Django VPS deploy

This skill **prepares and explains. It never connects to a server.** It generates files that get
committed to the repo, and the person runs the server commands themselves over SSH. That keeps them in
control of a machine that may also host other apps.

Stack: Ubuntu, Python venv, Gunicorn on `127.0.0.1:<port>` managed by systemd, Caddy in front for HTTPS
and static files. Scripts need only the Python 3.9+ standard library. First time? Run
`python scripts/selftest.py`, which should print 27/27 checks passed (26 on Windows without bash).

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
  DEPLOY.md's first step checks that the port, domain and service name are free.

## 3. Generate the files

```bash
python scripts/generate.py path/to/repo --name NAME --domain DOMAINS --repo URL --user USER \
       [--port 8001] [--branch main] [--app-root /var/www/NAME]
```

It writes `deploy/` in the repo: `NAME.service`, `Caddyfile.NAME`, `env.example`, `redeploy.sh`,
`settings_snippet.py` and `DEPLOY.md`. None of these hold secrets; the real `.env` is created on the
server in DEPLOY.md step 3 with a freshly generated key. Have the person commit and push `deploy/`.

Show them `DEPLOY.md` and walk through it section by section when they're ready. Point out:
- Run server commands **one line at a time**.
- The Caddy step **backs up the Caddyfile and runs `caddy validate` before reloading**, so a mistake
  can't take down the other sites on the server.
- After the first deploy, updates are one command: `bash /var/www/NAME/app/deploy/redeploy.sh`.

## 4. Help when something fails

Ask the person to paste the exact output. DEPLOY.md's troubleshooting table covers the common cases
(502 means Gunicorn isn't running or the ports don't match; 400 means the domain isn't in
`DJANGO_ALLOWED_HOSTS`; CSRF failures mean `DJANGO_CSRF_TRUSTED_ORIGINS` or `SECURE_PROXY_SSL_HEADER`
is missing; no CSS means collectstatic or the Caddy `root` path). The service log is always the first
place to look: `sudo journalctl -u NAME -n 50 --no-pager`.

`references/notes.md` covers PostgreSQL, media uploads, several apps on one server, and firewall setup.

## Don'ts

- Don't ask for, or put, real secrets (keys, passwords, tokens) in generated files or in chat.
  The secret key is generated on the server.
- Don't suggest editing `/etc/caddy/Caddyfile` with a pasted block in nano. Use the `tee -a` step from
  the committed file, which avoids paste corruption.
- Don't suggest `chmod 777`, running Gunicorn as root, or turning off the firewall.
- Don't overwrite or reload another app's config. Every generated name includes the service name.
