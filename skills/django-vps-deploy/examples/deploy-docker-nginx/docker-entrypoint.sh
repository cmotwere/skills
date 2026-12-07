#!/bin/sh
# Runs before Gunicorn each time the container starts.
set -e
python manage.py migrate --noinput
python manage.py collectstatic --noinput
exec "$@"
