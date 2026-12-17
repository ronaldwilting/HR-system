"""
Imports public holidays for the Netherlands and England.

    python manage.py import_public_holidays 2027

Review them under /system/ afterwards: remove days your organisation works on,
for example Liberation Day in years the company does not give it off.
"""

from django.core.management.base import BaseCommand

from leave.services import import_public_holidays


class Command(BaseCommand):
    help = "Import public holidays for one year."

    def add_arguments(self, parser):
        parser.add_argument("year", type=int)

    def handle(self, year, **options):
        self.stdout.write(self.style.SUCCESS(f"Imported {import_public_holidays(year)} public holidays for {year}."))
