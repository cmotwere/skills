#!/usr/bin/env bash
# Update sample-site on the server: bash /var/www/sample-site/app/deploy/redeploy.sh
set -euo pipefail

APP_ROOT="/var/www/sample-site"
SERVICE="sample-site"
PORT="8011"
HOST="example.com"

cd "$APP_ROOT/app"
echo "==> Pulling main"
git pull --ff-only origin main

echo "==> Installing requirements"
"$APP_ROOT/venv/bin/pip" install -q -r "/var/www/sample-site/app/requirements.txt"

echo "==> Migrating and collecting static files"
cd "/var/www/sample-site/app"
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

code=$(curl -s -o /dev/null -w "%{http_code}" -H "Host: $HOST" "http://127.0.0.1:$PORT/" || echo 000)
if [ "$code" -ge 500 ] || [ "$code" = "000" ]; then
    echo "!! App answered HTTP $code."
    echo "Check: sudo journalctl -u $SERVICE -n 50 --no-pager"
    exit 1
fi
echo "OK: $SERVICE is running (HTTP $code). Live at https://$HOST"
