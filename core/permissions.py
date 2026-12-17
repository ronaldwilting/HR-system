"""
Who may see or do what. All access checks live here so they are easy to review.

Rules follow the roles table in the functional design:
- Employees see their own data.
- Line managers see basic details, leave and absence dates of their direct reports,
  never medical or return-to-work notes, personal details or documents.
- HR sees everything for employees of the entities they are HR for.
- Admin (Django superuser) manages system settings and reads the audit log,
  but gets no personnel data unless they also hold the HR role.
"""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .models import Employee


def current_employee(user):
    if not user.is_authenticated:
        return None
    return getattr(user, "employee", None)


def hr_entity_ids(employee):
    if employee is None:
        return set()
    cache = getattr(employee, "_hr_entity_ids", None)
    if cache is None:
        cache = set(employee.hr_for_entities.values_list("id", flat=True))
        employee._hr_entity_ids = cache
    return cache


def is_hr(employee):
    return bool(hr_entity_ids(employee))


def is_hr_for(viewer, employee):
    return employee is not None and employee.entity_id in hr_entity_ids(viewer)


def is_manager(employee):
    return employee is not None and employee.direct_reports.exists()


def is_manager_of(viewer, employee):
    return viewer is not None and employee is not None and employee.manager_id == viewer.id


def is_self(viewer, employee):
    return viewer is not None and employee is not None and viewer.id == employee.id


def employees_for_hr(viewer):
    return Employee.objects.filter(entity_id__in=hr_entity_ids(viewer))


def can_view_basic_details(viewer, employee):
    return is_self(viewer, employee) or is_manager_of(viewer, employee) or is_hr_for(viewer, employee)


def can_view_full_file(viewer, employee):
    """Personal details, emergency contacts, documents, job history."""
    return is_self(viewer, employee) or is_hr_for(viewer, employee)


def can_manage_file(viewer, employee):
    return is_hr_for(viewer, employee)


def can_view_leave(viewer, employee):
    return can_view_basic_details(viewer, employee)


def can_decide_leave(viewer, employee):
    return (is_manager_of(viewer, employee) or is_hr_for(viewer, employee)) and not is_self(viewer, employee)


def can_report_sickness_for(viewer, employee):
    return is_self(viewer, employee) or is_manager_of(viewer, employee) or is_hr_for(viewer, employee)


def can_view_absence_dates(viewer, employee):
    return can_view_basic_details(viewer, employee)


def can_view_sickness_notes(viewer, employee):
    """Return-to-work notes are for HR only, not the manager and not other staff."""
    return is_hr_for(viewer, employee)


def can_read_audit_log(user):
    return user.is_superuser or is_hr(current_employee(user))


def employee_required(view):
    """The signed-in user must be linked to an Employee record."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.employee is None:
            return render(request, "core/no_access.html", status=403)
        return view(request, *args, **kwargs)

    return wrapper


def hr_required(view):
    @wraps(view)
    @employee_required
    def wrapper(request, *args, **kwargs):
        if not is_hr(request.employee):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def manager_required(view):
    @wraps(view)
    @employee_required
    def wrapper(request, *args, **kwargs):
        if not is_manager(request.employee):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
