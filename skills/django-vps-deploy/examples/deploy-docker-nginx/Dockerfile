# Image for sample-site. Built from the repository root by compose.yaml.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# a fixed, unprivileged user (uid 1000) owns the app; the server gives it the static, media and data folders
RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt gunicorn

COPY --chown=app:app . /app
RUN chmod +x /app/deploy-dn/docker-entrypoint.sh

USER app
WORKDIR /app
EXPOSE 8000
ENTRYPOINT ["/app/deploy-dn/docker-entrypoint.sh"]
CMD ["gunicorn", "mysite.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", "--access-logfile", "-"]
