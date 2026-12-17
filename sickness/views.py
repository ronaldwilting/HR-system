from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import audit
from core import permissions as perms
from core.models import AuditEvent, Employee
from core.notify import notify

from .models import Absence, ReturnToWorkNote

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ReportSickForm(forms.Form):
    start_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate, label="First day of sickness")

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.employee = employee

    def clean_start_date(self):
        start = self.cleaned_data["start_date"]
        if start > timezone.localdate():
            raise forms.ValidationError("You cannot report sickness for a future date.")
        if Absence.objects.filter(employee=self.employee, end_date__isnull=True).exists():
            raise forms.ValidationError("There is already an open sickness report. Report recovery first.")
        if Absence.objects.filter(employee=self.employee, start_date__lte=start, end_date__gte=start).exists():
            raise forms.ValidationError("This date falls inside an earlier sickness period.")
        return start


class RecoveryForm(forms.Form):
    end_date = forms.DateField(widget=DATE_INPUT, initial=timezone.localdate, label="Last day of sickness")


class AbsenceEditForm(forms.ModelForm):
    class Meta:
        model = Absence
        fields = ["start_date", "end_date", "fit_note_received"]
        widgets = {"start_date": DATE_INPUT, "end_date": DATE_INPUT}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("end_date") and cleaned.get("start_date") and cleaned["end_date"] < cleaned["start_date"]:
            raise forms.ValidationError("The last day cannot be before the first day.")
        return cleaned


class NoteForm(forms.ModelForm):
    class Meta:
        model = ReturnToWorkNote
        fields = ["text"]
        labels = {"text": "Note"}
        help_texts = {"text": "Do not record a diagnosis or other medical details."}


def _notify_reported(absence, reported_by):
    employee = absence.employee
    entity = employee.entity
    by = "" if reported_by == employee else f" (reported by {reported_by})"
    body = f"{employee} is sick from {absence.start_date:%d %b %Y}{by}."
    recipients = [entity.hr_email]
    if employee.manager and employee.manager != reported_by:
        recipients.append(employee.manager.email)
    notify(recipients, f"Sickness report: {employee}", body)
    if entity.occupational_health_email:
        notify([entity.occupational_health_email], f"Sickness report: {employee}", body)


def _report(request, employee):
    form = ReportSickForm(request.POST or None, employee=employee)
    if request.method == "POST" and form.is_valid():
        absence = Absence.objects.create(
            employee=employee, start_date=form.cleaned_data["start_date"], reported_by=request.employee
        )
        audit.log(request, AuditEvent.ACTION_CREATE, absence, description="Reported sick")
        _notify_reported(absence, request.employee)
        messages.success(request, "The sickness report has been recorded. Get well soon.")
        return absence, form
    return None, form


@perms.employee_required
def my_sickness(request):
    me = request.employee
    absence, form = _report(request, me)
    if absence:
        return redirect("sickness:mine")
    return render(
        request,
        "sickness/my_sickness.html",
        {
            "form": form,
            "absences": me.absences.all(),
            "open_absence": me.absences.filter(end_date__isnull=True).first(),
            "recovery_form": RecoveryForm(),
        },
    )


@perms.employee_required
def report_for(request, pk):
    """A manager or HR reports someone sick, for instance after a phone call."""
    employee = get_object_or_404(Employee, pk=pk)
    if not perms.can_report_sickness_for(request.employee, employee):
        raise PermissionDenied
    absence, form = _report(request, employee)
    if absence:
        return redirect("sickness:detail", pk=absence.pk)
    return render(request, "people/form.html", {"form": form, "title": f"Report {employee} sick"})


@perms.employee_required
@require_POST
def report_recovered(request, pk):
    absence = get_object_or_404(Absence.objects.select_related("employee"), pk=pk)
    if not perms.can_report_sickness_for(request.employee, absence.employee):
        raise PermissionDenied
    form = RecoveryForm(request.POST)
    if form.is_valid() and absence.is_open:
        end = form.cleaned_data["end_date"]
        if end < absence.start_date:
            messages.error(request, "The last day of sickness cannot be before the first day.")
        else:
            absence.end_date = end
            absence.recovery_reported_at = timezone.now()
            absence.save(update_fields=["end_date", "recovery_reported_at"])
            audit.log(request, AuditEvent.ACTION_UPDATE, absence, description="Reported recovered")
            employee = absence.employee
            recipients = [employee.entity.hr_email]
            if employee.manager and employee.manager != request.employee:
                recipients.append(employee.manager.email)
            notify(recipients, f"Recovered: {employee}", f"{employee} is recovered; last sick day {end:%d %b %Y}.")
            messages.success(request, "Recovery recorded. Welcome back.")
    if perms.is_self(request.employee, absence.employee):
        return redirect("sickness:mine")
    return redirect("sickness:detail", pk=absence.pk)


@perms.employee_required
def overview(request):
    """Absences of the team (manager, dates only) or of the HR entities (HR)."""
    me = request.employee
    if perms.is_hr(me):
        people = perms.employees_for_hr(me)
    elif perms.is_manager(me):
        people = me.direct_reports.all()
    else:
        raise PermissionDenied
    absences = Absence.objects.filter(employee__in=people).select_related("employee__entity")
    show = request.GET.get("show", "open")
    if show == "open":
        absences = absences.filter(end_date__isnull=True)
    else:
        absences = absences.filter(Q(end_date__isnull=True) | Q(start_date__year__gte=timezone.localdate().year - 1))
    team = people.current().exclude(pk=me.pk)
    return render(
        request,
        "sickness/overview.html",
        {"absences": absences, "show": show, "team": team, "as_hr": perms.is_hr(me)},
    )


@perms.employee_required
def absence_detail(request, pk):
    absence = get_object_or_404(Absence.objects.select_related("employee__entity"), pk=pk)
    me = request.employee
    if not perms.can_view_absence_dates(me, absence.employee):
        raise PermissionDenied
    as_hr = perms.can_view_sickness_notes(me, absence.employee)
    context = {"absence": absence, "as_hr": as_hr, "recovery_form": RecoveryForm()}
    if as_hr:
        note_form = NoteForm(request.POST or None)
        if request.method == "POST" and note_form.is_valid():
            note = note_form.save(commit=False)
            note.absence = absence
            note.author = me
            note.save()
            audit.log(request, AuditEvent.ACTION_CREATE, note, description="Added return-to-work note")
            return redirect("sickness:detail", pk=absence.pk)
        context.update(
            {"notes": absence.notes.select_related("author"), "note_form": note_form, "milestones": absence.poortwachter_milestones()}
        )
    audit.log(request, AuditEvent.ACTION_VIEW, absence, description="Viewed sickness record" + (" with notes" if as_hr else ""))
    return render(request, "sickness/detail.html", context)


@perms.employee_required
def absence_edit(request, pk):
    absence = get_object_or_404(Absence.objects.select_related("employee"), pk=pk)
    if not perms.can_view_sickness_notes(request.employee, absence.employee):
        raise PermissionDenied
    form = AbsenceEditForm(request.POST or None, instance=absence)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit.log(request, AuditEvent.ACTION_UPDATE, absence, description="Changed: " + ", ".join(form.changed_data))
        return redirect("sickness:detail", pk=absence.pk)
    return render(request, "people/form.html", {"form": form, "title": f"Edit sickness record of {absence.employee}"})
