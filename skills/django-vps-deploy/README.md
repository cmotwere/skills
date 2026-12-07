# django-vps-deploy

**Put a Django app live on your own server, step by step.** Checks the project is ready, then generates
everything a Gunicorn deployment needs, under **systemd or Docker**, behind **Caddy or Nginx**, with HTTPS, a
filled-in guide and a one-command redeploy. Several apps on one server? One config, checked for clashes.

**Best for:** developers moving from `runserver` to a real VPS (DigitalOcean, Linode, Vultr, Hetzner) ·
people hosting several small apps on one server · students deploying a portfolio project

## Install

```bash
npx skills add cmotwere/skills --skill django-vps-deploy
```

Or copy this folder into `~/.claude/skills/django-vps-deploy/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **51/51 checks passed**.

## Ask it

- *"Deploy this Django app to my VPS."*
- *"Is my project ready for production?"*
- *"Set up a redeploy script for my server."*
- *"Deploy this with Docker behind the Nginx I already run."*
- *"I host three Django apps on one VPS: set them all up without clashing."*

## How it works

1. **Preflight:** finds `manage.py`, the settings and WSGI modules, and blocks on hard-coded `DEBUG` or
   `SECRET_KEY`, fixed `ALLOWED_HOSTS`, a missing `STATIC_ROOT` or a UTF-16 requirements file. It warns about
   CSRF and proxy settings.
2. **Generate:** asks for your domain, repo, Linux user and port (and systemd or Docker, Caddy or Nginx), then
   writes a `deploy/` folder you commit.
3. **Deploy:** you run the commands in `DEPLOY.md` over SSH, one at a time.

## What you get

| File | Purpose |
|---|---|
| `NAME.service` | systemd: Gunicorn on `127.0.0.1:PORT`, isolated, with an optional memory limit |
| `Dockerfile`, `compose.yaml`, `docker-entrypoint.sh` | Docker: non-root image, port published on 127.0.0.1 only, migrations on start, static/media/SQLite on the host |
| `Caddyfile.NAME` | Caddy: automatic HTTPS, static and media files, reverse proxy |
| `nginx.NAME.conf` | Nginx: server block for `sites-available`; certbot adds HTTPS |
| `server-check.sh` | run on the server first: lists existing apps, checks the port, name, domain and folder are free |
| `env.example` | the environment variables the app reads (no real secrets) |
| `redeploy.sh` | pull, update, restart, health check |
| `settings_snippet.py` | production settings to merge if preflight found gaps |
| `DEPLOY.md` | first-deploy commands with every value filled in, rollback and troubleshooting |

See real generated sets: [systemd + Caddy](examples/deploy/) ([DEPLOY.md](examples/deploy/DEPLOY.md)) ·
[Docker + Nginx](examples/deploy-docker-nginx/) ([DEPLOY.md](examples/deploy-docker-nginx/DEPLOY.md)) ·
[two apps on one server](examples/multi-app/) ([SERVER.md](examples/multi-app/SERVER.md)).

## Built for shared servers

Each app gets its own service name, port, folder and site config. `server-check.sh` lists what's already on the
server and stops you if anything is taken, or if the other web server is running. The guide validates the web
server config (`caddy validate` or `nginx -t`) before reloading, so a mistake can't take your other sites down, and
registers each app in `/var/www/APPS.tsv` for the next one.

With `--config apps.json`, several apps are generated together: clashing names, ports, domains and folders are
refused, memory limits keep one app from starving the others, and `SERVER.md` gives you an overview and one update
command per app.

## What it never does

It never connects to your server or asks for passwords and keys. You run every command, and the secret
key is generated on the server.

## Folder layout

```
django-vps-deploy/
├── SKILL.md        instructions the agent follows
├── README.md       this page
├── scripts/        the code, including selftest.py
├── references/     detailed rules and how-tos the agent reads when needed
├── assets/         sample inputs used by the self-test
└── examples/       real output generated from the samples
```

---

Part of [cmotwere/skills](https://github.com/cmotwere/skills). MIT licensed. Issues and suggestions welcome.
