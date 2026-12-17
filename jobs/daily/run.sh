#!/usr/bin/env bash
# Daily job for Azure App Service (a scheduled WebJob). See docs/deployment-azure.md.
set -euo pipefail
cd "${APP_PATH:-/home/site/wwwroot}"
python manage.py run_daily_jobs
