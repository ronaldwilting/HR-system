#!/usr/bin/env bash
# Startup command for Azure App Service (Linux, Python).
# Applies database migrations, then starts the web server.
set -euo pipefail
python manage.py migrate --noinput
exec gunicorn config.wsgi --bind=0.0.0.0:${PORT:-8000} --workers=2 --timeout=60 --access-logfile=-
