"""
Creates next year's leave balances. Run in December, then carry over in January.

    python manage.py create_leave_balances 2027
"""

from django.core.management.base import BaseCommand

from leave.services import create_balances


class Command(BaseCommand):
    help = "Create yearly leave balances for all employees (existing balances are kept)."

    def add_arguments(self, parser):
        parser.add_argument("year", type=int)

    def handle(self, year, **options):
        self.stdout.write(self.style.SUCCESS(f"Created {create_balances(year)} balances for {year}."))
