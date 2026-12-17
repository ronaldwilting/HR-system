import calendar
import csv
import datetime
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import audit
from core import permissions as perms
from core.models import AuditEvent, Employee
from core.notify import notify
from sickness.models import Absence

from .forms import BalanceAdjustmentForm, DecisionForm, LeaveRequestForm
from .models import LeaveBalance, LeaveRequest, PublicHoliday
from .services import create_balances, daterange, default_hours, working_days


def _year(request):
    value = request.GET.get("year", "")
    return int(value) if value.isdigit() and 2000 < int(value) < 2100 else timezone.localdate().year


@perms.employee_required
def my_leave(request):
    me = request.employee
    year = _year(request)
    return render(
        request,
        "leave/my_leave.html",
        {
            "year": year,
            "balances": me.leave_balances.filter(year=year).select_related("leave_type"),
            "requests": me.leave_requests.filter(start_date__year=year).select_related("leave_type"),
        },
    )


@perms.employee_required
def request_leave(request):
    me = request.employee
    form = LeaveRequestForm(request.POST or None, employee=me)
    if request.method == "POST" and form.is_valid():
        leave = form.save(commit=False)
        leave.employee = me
        leave.hours = form.cleaned_data["hours"]
        leave.save()
        approver = me.manager.email if me.manager else me.entity.hr_email
        notify(
            [approver],
            f"Leave request from {me}",
            f"{me} asked for {leave.leave_type.name.lower()} from {leave.start_date:%d %b %Y} "
            f"to {leave.end_date:%d %b %Y} ({leave.hours} hours). Please approve or reject it in the portal.",
        )
        messages.success(request, "Your leave request has been sent for approval.")
        return redirect("leave:my_leave")
    return render(request, "leave/request_form.html", {"form": form})


@perms.employee_required
def hours_preview(request):
    """HTMX: shows how many hours a period will cost, while the employee fills in the form."""
    try:
        start = datetime.date.fromisoformat(request.GET.get("start_date", ""))
        end = datetime.date.fromisoformat(request.GET.get("end_date", ""))
    except ValueError:
        return HttpResponse("")
    if end < start or (end - start).days > 366:
        return HttpResponse("")
    days = working_days(request.employee.entity, start, end)
    hours = default_hours(request.employee, start, end)
    return HttpResponse(f"{days} working day{'s' if days != 1 else ''}, {hours} hours")


@perms.employee_required
@require_POST
def cancel_leave(request, pk):
    leave = get_object_or_404(LeaveRequest, pk=pk, employee=request.employee)
    if not leave.can_be_cancelled:
        messages.error(request, "This request can no longer be cancelled.")
    else:
        was_approved = leave.status == LeaveRequest.STATUS_APPROVED
        leave.status = LeaveRequest.STATUS_CANCELLED
        leave.save(update_fields=["status"])
        if was_approved and leave.employee.manager:
            notify(
                [leave.employee.manager.email],
                f"{leave.employee} cancelled approved leave",
                f"{leave.employee} cancelled their leave from {leave.start_date:%d %b %Y} to {leave.end_date:%d %b %Y}.",
            )
        messages.success(request, "Leave cancelled.")
    return redirect("leave:my_leave")


def _approvable(me):
    team = Q(employee__manager=me)
    hr = Q(employee__entity_id__in=perms.hr_entity_ids(me))
    return LeaveRequest.objects.filter(team | hr).exclude(employee=me)


@perms.employee_required
def approvals(request):
    me = request.employee
    if not (perms.is_manager(me) or perms.is_hr(me)):
        raise PermissionDenied
    pending = (
        _approvable(me)
        .filter(status=LeaveRequest.STATUS_PENDING)
        .select_related("employee", "leave_type")
        .order_by("start_date")
    )
    rows = []
    for leave in pending:
        balance = LeaveBalance.objects.filter(
            employee=leave.employee, leave_type=leave.leave_type, year=leave.start_date.year
        ).first()
        rows.append((leave, balance))
    return render(request, "leave/approvals.html", {"rows": rows})


@perms.employee_required
@require_POST
def decide(request, pk):
    leave = get_object_or_404(LeaveRequest.objects.select_related("employee", "leave_type"), pk=pk)
    if not perms.can_decide_leave(request.employee, leave.employee):
        raise PermissionDenied
    form = DecisionForm(request.POST)
    if form.is_valid() and leave.status == LeaveRequest.STATUS_PENDING:
        approved = form.cleaned_data["decision"] == "approve"
        leave.status = LeaveRequest.STATUS_APPROVED if approved else LeaveRequest.STATUS_REJECTED
        leave.decided_by = request.employee
        leave.decided_at = timezone.now()
        leave.decision_comment = form.cleaned_data["comment"]
        leave.save()
        audit.log(request, AuditEvent.ACTION_UPDATE, leave, description=f"Leave request {leave.status}")
        comment = f"\n\nComment: {leave.decision_comment}" if leave.decision_comment else ""
        notify(
            [leave.employee.email],
            f"Your leave request was {leave.status}",
            f"Your {leave.leave_type.name.lower()} from {leave.start_date:%d %b %Y} to {leave.end_date:%d %b %Y} "
            f"was {leave.status} by {request.employee}.{comment}",
        )
    if request.headers.get("HX-Request"):
        return render(request, "leave/_decided_row.html", {"leave": leave})
    return redirect("leave:approvals")


def _calendar_people(me):
    """Whose leave this person may see in the calendar: their team, plus everyone in their HR entities."""
    ids = set(me.direct_reports.current().values_list("id", flat=True))
    ids |= set(perms.employees_for_hr(me).current().values_list("id", flat=True))
    if ids:
        ids.add(me.id)
    return Employee.objects.filter(id__in=ids).select_related("entity")


@perms.employee_required
def team_calendar(request):
    me = request.employee
    people = _calendar_people(me)
    if not people:
        raise PermissionDenied
    today = timezone.localdate()
    try:
        month = datetime.date.fromisoformat(request.GET.get("month", "") + "-01")
    except ValueError:
        month = today.replace(day=1)
    last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
    days = list(daterange(month, last))
    holidays = {(h.country, h.date): h.name for h in PublicHoliday.objects.filter(date__gte=month, date__lte=last)}

    leave = LeaveRequest.objects.filter(
        employee__in=people,
        status__in=[LeaveRequest.STATUS_APPROVED, LeaveRequest.STATUS_PENDING],
        start_date__lte=last,
        end_date__gte=month,
    )
    absences = Absence.objects.filter(employee__in=people, start_date__lte=last).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=month)
    )
    marks = {}
    for item in leave:
        code = "L" if item.status == LeaveRequest.STATUS_APPROVED else "P"
        for day in daterange(max(item.start_date, month), min(item.end_date, last)):
            marks[(item.employee_id, day)] = code
    for item in absences:
        # Managers see that someone is absent, never why.
        # An open absence runs until today, not into the future.
        for day in daterange(max(item.start_date, month), min(item.end_date or today, last)):
            marks[(item.employee_id, day)] = "S"

    rows = []
    for person in people:
        cells = []
        for day in days:
            holiday = holidays.get((person.entity.country, day))
            cells.append(
                {
                    "mark": marks.get((person.id, day), ""),
                    "weekend": day.weekday() >= 5,
                    "holiday": holiday,
                }
            )
        rows.append((person, cells))
    previous_month = (month - datetime.timedelta(days=1)).replace(day=1)
    next_month = last + datetime.timedelta(days=1)
    return render(
        request,
        "leave/team_calendar.html",
        {
            "month": month,
            "days": days,
            "rows": rows,
            "previous_month": previous_month.strftime("%Y-%m"),
            "next_month": next_month.strftime("%Y-%m"),
        },
    )


@perms.employee_required
def employee_leave(request, pk):
    """Leave of one employee, for their manager or HR."""
    employee = get_object_or_404(Employee, pk=pk)
    if not perms.can_view_leave(request.employee, employee):
        raise PermissionDenied
    year = _year(request)
    return render(
        request,
        "leave/employee_leave.html",
        {
            "employee": employee,
            "year": year,
            "balances": employee.leave_balances.filter(year=year).select_related("leave_type"),
            "requests": employee.leave_requests.filter(start_date__year=year).select_related("leave_type"),
            "can_manage": perms.is_hr_for(request.employee, employee),
        },
    )


@perms.employee_required
@require_POST
def create_employee_balances(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    if not perms.is_hr_for(request.employee, employee):
        raise PermissionDenied
    year = _year(request)
    created = create_balances(year, Employee.objects.filter(pk=employee.pk))
    messages.success(request, f"{created} balance(s) created for {year}.")
    return redirect(reverse("leave:employee", args=[employee.pk]) + f"?year={year}")


@perms.employee_required
def adjust_balance(request, pk):
    balance = get_object_or_404(LeaveBalance.objects.select_related("employee", "leave_type"), pk=pk)
    if not perms.is_hr_for(request.employee, balance.employee):
        raise PermissionDenied
    form = BalanceAdjustmentForm(request.POST or None, instance=balance)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit.log(request, AuditEvent.ACTION_UPDATE, balance, description="Adjusted leave balance")
        messages.success(request, "Balance saved.")
        return redirect(reverse("leave:employee", args=[balance.employee_id]) + f"?year={balance.year}")
    return render(request, "people/form.html", {"form": form, "title": f"Adjust balance: {balance}"})


@perms.hr_required
def payroll_export(request):
    """CSV for payroll: per employee, leave hours and sick days in a month."""
    try:
        month = datetime.date.fromisoformat(request.GET.get("month", "") + "-01")
    except ValueError:
        today = timezone.localdate()
        return render(request, "leave/payroll_export.html", {"default_month": today.strftime("%Y-%m")})
    last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
    employees = perms.employees_for_hr(request.employee).select_related("entity")
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="payroll-{month:%Y-%m}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Entity", "Employee", "Email", "Leave type", "Leave hours", "Sick calendar days", "Sick working days"])
    for employee in employees:
        totals = {}
        for leave in employee.leave_requests.filter(
            status=LeaveRequest.STATUS_APPROVED, start_date__lte=last, end_date__gte=month
        ).select_related("leave_type"):
            # Spread the request's hours evenly over its working days, and count those in this month.
            total_days = working_days(employee.entity, leave.start_date, leave.end_date) or 1
            in_month = working_days(employee.entity, max(leave.start_date, month), min(leave.end_date, last))
            hours = (leave.hours * Decimal(in_month) / Decimal(total_days)).quantize(Decimal("0.01"))
            totals[leave.leave_type.name] = totals.get(leave.leave_type.name, Decimal(0)) + hours
        sick_calendar = sick_working = 0
        for absence in employee.absences.filter(start_date__lte=last).filter(
            Q(end_date__isnull=True) | Q(end_date__gte=month)
        ):
            start = max(absence.start_date, month)
            end = min(absence.end_date or timezone.localdate(), last)
            if end < start:
                continue
            sick_calendar += (end - start).days + 1
            sick_working += working_days(employee.entity, start, end)
        if not totals and not sick_calendar:
            continue
        for index, (type_name, hours) in enumerate(sorted(totals.items()) or [("", "")]):
            writer.writerow(
                [
                    employee.entity.name,
                    employee.full_name,
                    employee.email,
                    type_name,
                    hours,
                    sick_calendar if index == 0 else "",
                    sick_working if index == 0 else "",
                ]
            )
    audit.log(request, AuditEvent.ACTION_EXPORT, object_type="payroll export", description=f"Payroll export {month:%Y-%m}")
    return response
