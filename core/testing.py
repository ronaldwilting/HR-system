"""Helpers to build test data quickly. Used by the tests of every app."""

import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model

from leave.models import LeaveType

from .models import Employee, Entity


def make_entities():
    nl = Entity.objects.create(
        name="Test BV", country=Entity.COUNTRY_NL, statutory_leave_weeks=Decimal("4"), hr_email="hr-nl@example.com"
    )
    uk = Entity.objects.create(
        name="Test Ltd",
        country=Entity.COUNTRY_GB,
        statutory_leave_weeks=Decimal("4"),
        fit_note_after_days=7,
        hr_email="hr-uk@example.com",
    )
    LeaveType.objects.create(entity=nl, name="Statutory leave", carry_over_expiry_months=6)
    LeaveType.objects.create(entity=nl, name="Special leave", entitlement=LeaveType.ENTITLEMENT_NONE, deducts_from_balance=False)
    LeaveType.objects.create(entity=uk, name="Annual leave", carry_over_max_hours=Decimal("40"), carry_over_expiry_months=3)
    return nl, uk


def make_employee(entity, first_name, manager=None, hr_for=(), **kwargs):
    email = f"{first_name.lower()}@example.com"
    user = get_user_model().objects.create_user(username=email, email=email)
    employee = Employee.objects.create(
        user=user,
        email=email,
        first_name=first_name,
        last_name="Test",
        entity=entity,
        manager=manager,
        start_date=kwargs.pop("start_date", datetime.date(2020, 1, 1)),
        **kwargs,
    )
    if hr_for:
        employee.hr_for_entities.set(hr_for)
    return employee
