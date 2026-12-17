"""
Fills a LOCAL development database with made-up people, so you can try the portal.
Refuses to run unless DEBUG is on. Never run this against the production database.

    python manage.py load_demo_data
"""

import datetime
from decimal import Decimal

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import Employee, Entity
from leave.services import create_balances
from policies.models import Policy, PolicyVersion

PEOPLE = [
    # first, last, entity country, job title, manager first name, HR
    ("Hanna", "de Vries", "NL", "HR Manager", None, True),
    ("Mark", "Jansen", "NL", "Engineering Lead", None, False),
    ("Sophie", "Bakker", "NL", "RF Engineer", "Mark", False),
    ("Daan", "Visser", "NL", "RF Engineer", "Mark", False),
    ("Oliver", "Smith", "GB", "Operations Manager", None, False),
    ("Amelia", "Jones", "GB", "Project Engineer", "Oliver", False),
]


class Command(BaseCommand):
    help = "Create made-up employees for local testing (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("load_demo_data only runs with DJANGO_DEBUG=true, on a local database.")
        call_command("setup_initial_data")
        entities = {e.country: e for e in Entity.objects.all()}
        by_name = {}
        for first, last, country, title, manager, hr in PEOPLE:
            employee, _ = Employee.objects.get_or_create(
                email=f"{first.lower()}@example.com",
                defaults={
                    "first_name": first,
                    "last_name": last,
                    "entity": entities[country],
                    "job_title": title,
                    "manager": by_name.get(manager),
                    "start_date": datetime.date(2022, 3, 1),
                    "contract_hours_per_week": Decimal("40"),
                    "extra_leave_hours_per_year": Decimal("16") if country == "NL" else Decimal("0"),
                },
            )
            if hr:
                employee.hr_for_entities.set(Entity.objects.all())
            by_name[first] = employee
        year = timezone.localdate().year
        create_balances(year)
        create_balances(year + 1)
        policy, created = Policy.objects.get_or_create(title="Code of conduct")
        if created:
            PolicyVersion.objects.create(
                policy=policy, version="1.0", body="Treat colleagues, customers and partners with respect."
            )
        self.stdout.write(self.style.SUCCESS("Demo data loaded. Start the server and open /dev-login/."))
