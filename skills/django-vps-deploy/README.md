# django-vps-deploy

**Put a Django app live on your own server, step by step.** Checks the project is ready, then generates
everything a Gunicorn + systemd + Caddy deployment needs, with automatic HTTPS, a filled-in guide and a
one-command redeploy.

**Best for:** developers moving from `runserver` to a real VPS (DigitalOcean, Linode, Vultr, Hetzner) ·
people hosting several small apps on one server · students deploying a portfolio project

## Install

```bash
npx skills add cmotwere/skills --skill django-vps-deploy
```

Or copy this folder into `~/.claude/skills/django-vps-deploy/` (Claude Code), or zip it and upload it in claude.ai
under Settings → Capabilities → Skills. Needs Python 3.9 or newer; no packages to install.

Check it works on your machine: `python scripts/selftest.py` should print **27/27 checks passed**.

## Ask it

- *"Deploy this Django app to my VPS."*
- *"Is my project ready for production?"*
- *"Set up a redeploy script for my server."*

## How it works

1. **Preflight:** finds `manage.py`, the settings and WSGI modules, and blocks on hard-coded `DEBUG` or
   `SECRET_KEY`, fixed `ALLOWED_HOSTS`, a missing `STATIC_ROOT` or a UTF-16 requirements file. It warns about
   CSRF and proxy settings.
2. **Generate:** asks for your domain, repo, Linux user and port, then writes a `deploy/` folder you commit.
3. **Deploy:** you run the commands in `DEPLOY.md` over SSH, one at a time.

## What you get

| File | Purpose |
|---|---|
| `NAME.service` | systemd unit running Gunicorn on `127.0.0.1:PORT` |
| `Caddyfile.NAME` | site block: automatic HTTPS, static and media files, reverse proxy |
| `env.example` | the environment variables the app reads (no real secrets) |
| `redeploy.sh` | pull, install, migrate, collectstatic, restart, health check |
| `settings_snippet.py` | production settings to merge if preflight found gaps |
| `DEPLOY.md` | first-deploy commands with every value filled in, rollback and troubleshooting |

See a real generated set: [examples/deploy/](examples/deploy/) ([DEPLOY.md](examples/deploy/DEPLOY.md)).

## Built for shared servers

Each app gets its own service name, port and Caddy block. The guide checks the port, domain and service
name are free first, and backs up the Caddyfile and runs `caddy validate` before reloading, so a mistake
can't take your other sites down.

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
