"""
Deletes leavers' data whose retention period has passed.

    python manage.py apply_retention            # report only, deletes nothing
    python manage.py apply_retention --apply    # really delete
"""

from django.core.management.base import BaseCommand

from core.retention import apply_retention


class Command(BaseCommand):
    help = "Delete or anonymise leavers' data after the retention period (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Actually delete. Without it, only report.")

    def handle(self, *args, **options):
        report = apply_retention(apply=options["apply"])
        prefix = "Deleted" if options["apply"] else "Would delete"
        for line in report.actions:
            self.stdout.write(f"{prefix}: {line}")
        if not report.actions:
            self.stdout.write("Nothing has reached the end of its retention period.")
