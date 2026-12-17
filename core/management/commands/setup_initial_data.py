"""
Creates the two legal entities with their default rules and leave types, and
imports public holidays. Safe to run more than once: existing rows are kept.

    python manage.py setup_initial_data
"""

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Entity
from leave.models import LeaveType
from leave.services import import_public_holidays

ENTITIES = [
    {
        "name": "Forefront RF Ltd",
        "country": Entity.COUNTRY_GB,
        "statutory_leave_weeks": Decimal("4"),  # 5.6 weeks minus bank holidays, which are never deducted
        "fit_note_after_days": 7,
        "retention_personnel_file_years": 6,
        "retention_sickness_years": 6,
        "retention_payroll_documents_years": 6,
        "retention_policy_signatures_years": 6,
        "leave_types": [
            {"name": "Annual leave", "entitlement": LeaveType.ENTITLEMENT_STATUTORY, "carry_over_max_hours": Decimal("40"), "carry_over_expiry_months": 3},
            {"name": "Extra contractual leave", "entitlement": LeaveType.ENTITLEMENT_CONTRACT_EXTRA, "carry_over_max_hours": Decimal("0")},
            {"name": "Special leave", "entitlement": LeaveType.ENTITLEMENT_NONE, "deducts_from_balance": False},
            {"name": "Unpaid leave", "entitlement": LeaveType.ENTITLEMENT_NONE, "deducts_from_balance": False},
        ],
    },
    {
        "name": "Forefront RF BV",
        "country": Entity.COUNTRY_NL,
        "statutory_leave_weeks": Decimal("4"),
        "fit_note_after_days": None,
        "retention_personnel_file_years": 2,
        "retention_sickness_years": 2,
        "retention_payroll_documents_years": 7,
        "retention_policy_signatures_years": 2,
        "leave_types": [
            {"name": "Statutory leave", "entitlement": LeaveType.ENTITLEMENT_STATUTORY, "carry_over_expiry_months": 6},
            {"name": "Extra leave", "entitlement": LeaveType.ENTITLEMENT_CONTRACT_EXTRA, "carry_over_expiry_months": 60},
            {"name": "Special leave", "entitlement": LeaveType.ENTITLEMENT_NONE, "deducts_from_balance": False},
            {"name": "Unpaid leave", "entitlement": LeaveType.ENTITLEMENT_NONE, "deducts_from_balance": False},
        ],
    },
]


class Command(BaseCommand):
    help = "Create the legal entities, default leave types and public holidays."

    def handle(self, *args, **options):
        for spec in ENTITIES:
            spec = dict(spec)
            leave_types = spec.pop("leave_types")
            name = spec.pop("name")
            entity, created = Entity.objects.get_or_create(name=name, defaults=spec)
            self.stdout.write(f"{'Created' if created else 'Kept'} entity {entity}")
            for order, lt in enumerate(leave_types):
                lt = dict(lt)
                _, created = LeaveType.objects.get_or_create(
                    entity=entity, name=lt.pop("name"), defaults={**lt, "sort_order": order}
                )
        year = timezone.localdate().year
        for y in (year, year + 1):
            count = import_public_holidays(y)
            self.stdout.write(f"Imported {count} public holidays for {y}")
        self.stdout.write(self.style.SUCCESS("Done. Review the settings under /system/ before go-live."))
