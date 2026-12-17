"""
Everything that needs to run once a day. Schedule this one command (see docs/deployment-azure.md).

    python manage.py run_daily_jobs
"""

import os

from django.core.management.base import BaseCommand

from core.retention import apply_retention
from policies.services import send_all_reminders


class Command(BaseCommand):
    help = "Daily jobs: policy reminders and retention clean-up."

    def handle(self, *args, **options):
        sent = send_all_reminders()
        self.stdout.write(f"Policy reminders sent: {sent}")

        auto_delete = os.environ.get("RETENTION_AUTO_DELETE", "false").lower() in ("1", "true", "yes")
        report = apply_retention(apply=auto_delete)
        prefix = "Deleted" if auto_delete else "Due for deletion (RETENTION_AUTO_DELETE is off)"
        for line in report.actions:
            self.stdout.write(f"{prefix}: {line}")
