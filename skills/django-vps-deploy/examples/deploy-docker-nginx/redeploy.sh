#!/usr/bin/env bash
# Update sample-site on the server: bash /var/www/sample-site/app/deploy-dn/redeploy.sh
# Rebuilds the image; the container runs migrate and collectstatic as it starts.
set -euo pipefail

APP_ROOT="/var/www/sample-site"
SERVICE="sample-site"
PORT="8011"
HOST="example.com"

cd "$APP_ROOT/app"
echo "==> Pulling main"
git pull --ff-only origin main

echo "==> Building and restarting $SERVICE"
docker compose -f "/var/www/sample-site/app/deploy-dn/compose.yaml" -p "sample-site" up -d --build
sleep 8

if ! docker compose -f "/var/www/sample-site/app/deploy-dn/compose.yaml" -p "sample-site" ps --status running --quiet | grep -q .; then
    echo "!! $SERVICE isn't running. Last log lines:"
    docker compose -f "/var/www/sample-site/app/deploy-dn/compose.yaml" -p "sample-site" logs --tail 40
    exit 1
fi

code=$(curl -s -o /dev/null -w "%{http_code}" -H "Host: $HOST" "http://127.0.0.1:$PORT/" || echo 000)
if [ "$code" -ge 500 ] || [ "$code" = "000" ]; then
    echo "!! App answered HTTP $code."
    docker compose -f "/var/www/sample-site/app/deploy-dn/compose.yaml" -p "sample-site" logs --tail 40
    exit 1
fi
echo "OK: $SERVICE is running (HTTP $code). Live at https://$HOST"
