# Server overview

2 apps behind Caddy, generated together by django-vps-deploy, so names,
ports, domains and folders were checked not to clash.

| App | Domains | Port | Runs with | Folder | Guide |
|---|---|---|---|---|---|
| shop-web | shop.example.com | 8001 | systemd | /var/www/shop-web | `/var/www/shop-web/app/deploy-multi/DEPLOY.md` |
| blog-web | blog.example.com | 8002 | docker | /var/www/blog-web | `/var/www/blog-web/app/deploy-multi/DEPLOY.md` |

Deploy them one at a time, following each app's DEPLOY.md. Each guide's last step adds the app to `/var/www/APPS.tsv`.

## Health of the whole server

```bash
systemctl status shop-web --no-pager
docker compose ls
ss -ltn | grep 127.0.0.1
sudo caddy validate --config /etc/caddy/Caddyfile
free -h
```

## Update every app

```bash
bash /var/www/shop-web/app/deploy-multi/redeploy.sh   # shop-web
bash /var/www/blog-web/app/deploy-multi/redeploy.sh   # blog-web
```

## Memory limits

shop-web 512M, blog-web 512M: an app that goes over its limit is restarted instead of slowing the
others down. Check use with `systemd-cgtop` (systemd) or `docker stats --no-stream` (Docker).
