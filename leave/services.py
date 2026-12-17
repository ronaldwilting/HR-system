"""Leave calculations: working days, yearly entitlement and carry-over."""

import datetime
from decimal import ROUND_HALF_UP, Decimal

import holidays as holidays_lib
from django.db import transaction

from core.models import Employee, Entity, add_months

from .models import LeaveBalance, LeaveRequest, LeaveType, PublicHoliday

TWO_PLACES = Decimal("0.01")


def daterange(start, end):
    day = start
    while day <= end:
        yield day
        day += datetime.timedelta(days=1)


def public_holiday_dates(country, start, end):
    return set(
        PublicHoliday.objects.filter(country=country, date__gte=start, date__lte=end).values_list("date", flat=True)
    )


def working_days(entity, start, end):
    """Monday to Friday, minus the entity's public holidays."""
    if end < start:
        return 0
    days_off = public_holiday_dates(entity.country, start, end)
    return sum(1 for day in daterange(start, end) if day.weekday() < 5 and day not in days_off)


def default_hours(employee, start, end):
    return (Decimal(working_days(employee.entity, start, end)) * employee.hours_per_day).quantize(TWO_PLACES)


def overlapping_requests(employee, start, end, exclude_pk=None):
    qs = LeaveRequest.objects.filter(
        employee=employee,
        status__in=[LeaveRequest.STATUS_PENDING, LeaveRequest.STATUS_APPROVED],
        start_date__lte=end,
        end_date__gte=start,
    )
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs


def employment_fraction(employee, year):
    """Share of the year the employee is employed, for pro-rata entitlement."""
    year_start, year_end = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    start = max(employee.start_date, year_start)
    end = min(employee.end_date or year_end, year_end)
    if end < start:
        return Decimal(0)
    days_in_year = (year_end - year_start).days + 1
    return Decimal((end - start).days + 1) / Decimal(days_in_year)


def yearly_entitlement(employee, leave_type, year):
    if leave_type.entitlement == LeaveType.ENTITLEMENT_STATUTORY:
        full = employee.entity.statutory_leave_weeks * employee.contract_hours_per_week
    elif leave_type.entitlement == LeaveType.ENTITLEMENT_CONTRACT_EXTRA:
        full = employee.extra_leave_hours_per_year
    else:
        return Decimal(0)
    return (full * employment_fraction(employee, year)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


@transaction.atomic
def create_balances(year, employees=None):
    """
    Create the yearly balance for every employee and every leave type that has an
    entitlement. Existing balances are left alone, so the command is safe to re-run.
    Returns the number of balances created.
    """
    employees = employees if employees is not None else Employee.objects.filter(anonymised_at__isnull=True)
    created = 0
    for employee in employees.select_related("entity"):
        if employment_fraction(employee, year) == 0:
            continue
        types = LeaveType.objects.filter(entity=employee.entity, is_active=True, deducts_from_balance=True)
        for leave_type in types:
            _, was_created = LeaveBalance.objects.get_or_create(
                employee=employee,
                leave_type=leave_type,
                year=year,
                defaults={"entitlement_hours": yearly_entitlement(employee, leave_type, year)},
            )
            created += int(was_created)
    return created


@transaction.atomic
def carry_over(from_year):
    """
    Move what is left of each balance in ``from_year`` into the next year's balance,
    capped and with an expiry date according to the leave type. Run it once,
    early in January, after all leave of the old year has been approved.
    Returns the number of balances updated.
    """
    to_year = from_year + 1
    updated = 0
    for old in LeaveBalance.objects.filter(year=from_year).select_related("leave_type", "employee"):
        remaining = max(old.remaining_hours, Decimal(0))
        cap = old.leave_type.carry_over_max_hours
        amount = min(remaining, cap) if cap is not None else remaining
        if amount <= 0:
            continue
        new, _ = LeaveBalance.objects.get_or_create(
            employee=old.employee,
            leave_type=old.leave_type,
            year=to_year,
            defaults={"entitlement_hours": yearly_entitlement(old.employee, old.leave_type, to_year)},
        )
        new.carried_over_hours = amount
        months = old.leave_type.carry_over_expiry_months
        new.carried_over_expires_on = (
            add_months(datetime.date(to_year, 1, 1), months) - datetime.timedelta(days=1) if months else None
        )
        new.save(update_fields=["carried_over_hours", "carried_over_expires_on"])
        updated += 1
    return updated


def import_public_holidays(year, country=None):
    """Fill the PublicHoliday table from the `holidays` package. UK uses England's bank holidays."""
    countries = [country] if country else [code for code, _ in Entity.COUNTRY_CHOICES]
    created = 0
    for code in countries:
        calendar = holidays_lib.country_holidays(
            code, subdiv="ENG" if code == "GB" else None, years=year, language="en_US" if code == "NL" else None
        )
        for day, name in sorted(calendar.items()):
            _, was_created = PublicHoliday.objects.get_or_create(country=code, date=day, defaults={"name": name})
            created += int(was_created)
    return created
