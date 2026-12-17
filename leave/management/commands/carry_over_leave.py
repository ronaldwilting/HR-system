"""
Moves unused leave into the next year, following each leave type's cap and expiry.
Run once in January, after the last leave of the old year has been approved.

    python manage.py carry_over_leave 2026
"""

from django.core.management.base import BaseCommand

from leave.services import carry_over


class Command(BaseCommand):
    help = "Carry over unused leave from the given year into the next year."

    def add_arguments(self, parser):
        parser.add_argument("from_year", type=int)

    def handle(self, from_year, **options):
        self.stdout.write(self.style.SUCCESS(f"Carried over leave for {carry_over(from_year)} balances."))
