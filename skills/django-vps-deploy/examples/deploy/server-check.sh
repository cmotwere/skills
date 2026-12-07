#!/usr/bin/env bash
# Run on the server before the first deploy of sample-site. It only reads; it changes nothing.
#   bash server-check.sh
set -u
NAME="sample-site"
PORT="8011"
DOMAIN="example.com"
APP_ROOT="/var/www/sample-site"
problems=0

echo "== Apps already registered on this server (/var/www/APPS.tsv)"
if [ -f /var/www/APPS.tsv ]; then cat /var/www/APPS.tsv; else echo "(none yet)"; fi

echo
echo "== Ports in use on 127.0.0.1"
ss -ltn | awk 'NR>1 {print $4}' | grep -E '^(127\.0\.0\.1|\[::1\]):' | sort -u || true

if ss -ltn | grep -q ":$PORT "; then
    echo "!! Port $PORT is already in use: generate again with another --port"; problems=1
fi
if systemctl list-unit-files "$NAME.service" 2>/dev/null | grep -q "$NAME.service"; then
    echo "!! A systemd service called $NAME already exists"; problems=1
fi
if command -v docker >/dev/null 2>&1 && docker compose ls 2>/dev/null | awk '{print $1}' | grep -qx "$NAME"; then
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
if systemctl is-active --quiet nginx 2>/dev/null; then
    echo "!! Nginx is running here. Only one web server can use ports 80 and 443:"
    echo "   generate with --proxy nginx to match, or move the other sites first."; problems=1
fi

for p in $(seq 8001 8099); do
    ss -ltn | grep -q ":$p " || { echo "Next free port from 8001: $p"; break; }
done

if [ "$problems" -eq 0 ]; then echo "OK: $NAME can use port $PORT, $DOMAIN and $APP_ROOT"; fi
exit "$problems"
