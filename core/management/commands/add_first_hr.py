"""
Creates the first HR person, who can then add everyone else in the portal.

    python manage.py add_first_hr hanna@example.com Hanna "de Vries" "Forefront RF BV" --start-date 2022-03-01

They get the HR role for all entities. Add --admin to also give the technical admin role
once they have signed in (or run make_admin later).
"""

import datetime

from django.core.management.base import BaseCommand, CommandError

from core.models import Employee, Entity


class Command(BaseCommand):
    help = "Create the first employee with the HR role for all entities."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("first_name")
        parser.add_argument("last_name")
        parser.add_argument("entity", help="Name of the entity they are employed by.")
        parser.add_argument("--start-date", default=None, help="YYYY-MM-DD, defaults to today.")

    def handle(self, email, first_name, last_name, entity, start_date, **options):
        entity_obj = Entity.objects.filter(name=entity).first()
        if entity_obj is None:
            names = ", ".join(Entity.objects.values_list("name", flat=True)) or "none (run setup_initial_data first)"
            raise CommandError(f"Unknown entity. Choose one of: {names}")
        employee, created = Employee.objects.get_or_create(
            email=email.strip().lower(),
            defaults={
                "first_name": first_name,
                "last_name": last_name,
                "entity": entity_obj,
                "start_date": datetime.date.fromisoformat(start_date) if start_date else datetime.date.today(),
            },
        )
        employee.hr_for_entities.set(Entity.objects.all())
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} {employee} with the HR role for all entities."))
