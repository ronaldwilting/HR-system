from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from leave.models import LeaveRequest
from people.models import ChangeRequest
from policies.models import Acknowledgement, Policy
from sickness.models import Absence

from . import permissions as perms
from .models import AuditEvent, Employee


@login_not_required
def health(request):
    """For Azure App Service health checks. Shows nothing about the data."""
    return HttpResponse("ok", content_type="text/plain")


def _outstanding_policies(employee):
    outstanding = []
    for policy in Policy.objects.for_employee(employee):
        version = policy.current_version
        if version is None:
            continue
        ack = Acknowledgement.objects.filter(employee=employee, version=version).first()
        if ack is None or not ack.is_complete:
            outstanding.append((policy, version))
    return outstanding


@perms.employee_required
def dashboard(request):
    me = request.employee
    today = timezone.localdate()
    context = {
        "balances": me.leave_balances.filter(year=today.year).select_related("leave_type"),
        "my_open_requests": me.leave_requests.filter(status=LeaveRequest.STATUS_PENDING),
        "my_open_absence": me.absences.filter(end_date__isnull=True).first(),
        "outstanding_policies": _outstanding_policies(me),
    }
    if perms.is_manager(me):
        reports = me.direct_reports.current()
        context["team_requests"] = LeaveRequest.objects.filter(
            employee__in=reports, status=LeaveRequest.STATUS_PENDING
        ).select_related("employee", "leave_type")
        context["team_absent"] = Absence.objects.filter(
            employee__in=reports, start_date__lte=today
        ).filter(Q(end_date__isnull=True) | Q(end_date__gte=today)).select_related("employee")
    if perms.is_hr(me):
        hr_employees = perms.employees_for_hr(me)
        context["hr_pending_changes"] = ChangeRequest.objects.filter(
            employee__in=hr_employees, status=ChangeRequest.STATUS_PENDING
        ).count()
        context["hr_open_absences"] = Absence.objects.filter(employee__in=hr_employees, end_date__isnull=True).count()
    return render(request, "core/dashboard.html", context)


def audit_log(request):
    if not perms.can_read_audit_log(request.user):
        raise PermissionDenied
    events = AuditEvent.objects.select_related("subject")
    if not request.user.is_superuser:
        # HR sees events about employees of their own entities.
        events = events.filter(subject__entity_id__in=perms.hr_entity_ids(request.employee))
    employee_id = request.GET.get("employee")
    if employee_id and employee_id.isdigit():
        events = events.filter(subject_id=employee_id)
    page = Paginator(events, 50).get_page(request.GET.get("page"))
    return render(request, "core/audit_log.html", {"page": page, "employee_id": employee_id or ""})


@login_not_required
@require_http_methods(["GET", "POST"])
def dev_login(request):
    """
    Development only: sign in as any employee without Microsoft 365.
    Only available when DEBUG and DEV_LOGIN_ENABLED are both on.
    """
    if not settings.DEV_LOGIN_ENABLED:
        raise Http404
    if request.method == "POST":
        employee = Employee.objects.get(pk=request.POST["employee"])
        user = employee.user
        if user is None:
            User = get_user_model()
            user, _ = User.objects.get_or_create(username=employee.email, defaults={"email": employee.email})
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("core:dashboard")
    employees = Employee.objects.current().select_related("entity")
    return render(request, "core/dev_login.html", {"employees": employees})
