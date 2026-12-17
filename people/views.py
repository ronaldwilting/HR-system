import json
import os

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import audit
from core import permissions as perms
from core.models import AuditEvent, Employee
from core.notify import notify

from .forms import (
    DecisionForm,
    DocumentForm,
    EmergencyContactForm,
    EmployeeForm,
    JobChangeForm,
    PersonalDetailsForm,
)
from .models import ChangeRequest, Document, EmergencyContact, PersonalDetails

VIEW = AuditEvent.ACTION_VIEW
CREATE = AuditEvent.ACTION_CREATE
UPDATE = AuditEvent.ACTION_UPDATE
DELETE = AuditEvent.ACTION_DELETE


def _employee_or_403(request, pk, check):
    employee = get_object_or_404(Employee.objects.select_related("entity", "manager"), pk=pk)
    if not check(request.employee, employee):
        raise PermissionDenied
    return employee


@perms.employee_required
def my_file(request):
    return redirect("people:detail", pk=request.employee.pk)


@perms.employee_required
def employee_list(request):
    me = request.employee
    if perms.is_hr(me):
        employees = perms.employees_for_hr(me).select_related("entity", "manager")
        if request.GET.get("show") != "all":
            employees = employees.current()
    elif perms.is_manager(me):
        employees = me.direct_reports.current().select_related("entity")
    else:
        raise PermissionDenied
    return render(
        request,
        "people/employee_list.html",
        {"employees": employees, "show_all": request.GET.get("show") == "all", "as_hr": perms.is_hr(me)},
    )


@perms.employee_required
def employee_detail(request, pk):
    me = request.employee
    employee = _employee_or_403(request, pk, perms.can_view_basic_details)
    full = perms.can_view_full_file(me, employee)
    context = {"employee": employee, "full": full, "can_manage": perms.can_manage_file(me, employee)}
    if full:
        context.update(
            {
                "details": PersonalDetails.objects.filter(employee=employee).first(),
                "contacts": employee.emergency_contacts.all(),
                "job_history": employee.job_history.all(),
                "documents": employee.documents.all()
                if perms.is_hr_for(me, employee)
                else employee.documents.filter(visible_to_employee=True),
                "change_requests": employee.change_requests.all()[:10],
                "is_self": perms.is_self(me, employee),
            }
        )
        audit.log(request, VIEW, employee, description="Viewed personnel file")
    else:
        audit.log(request, VIEW, employee, description="Viewed basic details")
    return render(request, "people/employee_detail.html", context)


@perms.hr_required
def employee_create(request):
    form = EmployeeForm(request.POST or None, hr_entity_ids=perms.hr_entity_ids(request.employee))
    if request.method == "POST" and form.is_valid():
        employee = form.save()
        PersonalDetails.objects.get_or_create(employee=employee)
        audit.log(request, CREATE, employee, description="Created employee")
        messages.success(request, f"{employee} has been added. They can now sign in with Microsoft 365.")
        return redirect("people:detail", pk=employee.pk)
    return render(request, "people/form.html", {"form": form, "title": "Add employee"})


@perms.employee_required
def employee_edit(request, pk):
    employee = _employee_or_403(request, pk, perms.can_manage_file)
    hr_ids = perms.hr_entity_ids(request.employee)
    # HR roles for entities outside this HR person's own scope are kept as they are.
    kept_hr_roles = list(employee.hr_for_entities.exclude(id__in=hr_ids))
    form = EmployeeForm(request.POST or None, instance=employee, hr_entity_ids=hr_ids)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            employee = form.save()
            employee.hr_for_entities.add(*kept_hr_roles)
        audit.log(request, UPDATE, employee, description="Changed: " + ", ".join(form.changed_data))
        messages.success(request, "Saved.")
        return redirect("people:detail", pk=employee.pk)
    return render(request, "people/form.html", {"form": form, "title": f"Edit {employee}", "employee": employee})


@perms.employee_required
def personal_details_edit(request, pk):
    """HR edits personal details directly."""
    employee = _employee_or_403(request, pk, perms.can_manage_file)
    details, _ = PersonalDetails.objects.get_or_create(employee=employee)
    form = PersonalDetailsForm(request.POST or None, instance=details)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit.log(request, UPDATE, details, description="Changed: " + ", ".join(form.changed_data))
        messages.success(request, "Personal details saved.")
        return redirect("people:detail", pk=employee.pk)
    return render(
        request, "people/form.html", {"form": form, "title": f"Personal details of {employee}", "employee": employee}
    )


@perms.employee_required
def request_change(request):
    """The employee proposes new personal details; HR approves them."""
    employee = request.employee
    details, _ = PersonalDetails.objects.get_or_create(employee=employee)
    form = PersonalDetailsForm(request.POST or None, instance=details)
    if request.method == "POST" and form.is_valid():
        changes = {}
        for field in form.changed_data:
            old = getattr(PersonalDetails.objects.get(pk=details.pk), field)
            new = form.cleaned_data[field]
            changes[field] = {"old": str(old) if old not in (None, "") else "", "new": str(new) if new else ""}
        if not changes:
            messages.info(request, "Nothing was changed.")
            return redirect("people:my_file")
        change = ChangeRequest.objects.create(employee=employee, changes=changes)
        audit.log(request, CREATE, change, description="Requested change to personal details")
        notify(
            [employee.entity.hr_email],
            "Change request for personal details",
            f"{employee} has asked to change their personal details. Please review the request in the portal.",
        )
        messages.success(request, "Your request has been sent to HR.")
        return redirect("people:my_file")
    return render(
        request,
        "people/form.html",
        {
            "form": form,
            "title": "Request a change to my details",
            "intro": "HR checks your changes before they are saved.",
        },
    )


@perms.hr_required
def change_request_list(request):
    pending = ChangeRequest.objects.filter(
        employee__in=perms.employees_for_hr(request.employee), status=ChangeRequest.STATUS_PENDING
    ).select_related("employee")
    return render(request, "people/change_requests.html", {"requests": pending})


@perms.employee_required
@require_POST
def change_request_decide(request, pk):
    change = get_object_or_404(ChangeRequest.objects.select_related("employee"), pk=pk)
    if not perms.is_hr_for(request.employee, change.employee) or perms.is_self(request.employee, change.employee):
        raise PermissionDenied
    form = DecisionForm(request.POST)
    if not form.is_valid() or change.status != ChangeRequest.STATUS_PENDING:
        messages.error(request, "This request could not be processed.")
        return redirect("people:change_requests")
    with transaction.atomic():
        if form.cleaned_data["decision"] == "approve":
            details, _ = PersonalDetails.objects.get_or_create(employee=change.employee)
            data = {field: values["new"] for field, values in change.changes.items()}
            details_form = PersonalDetailsForm(
                {**PersonalDetailsForm(instance=details).initial, **data}, instance=details
            )
            if not details_form.is_valid():
                messages.error(request, "The requested values are not valid: " + details_form.errors.as_text())
                return redirect("people:change_requests")
            details_form.save()
            change.status = ChangeRequest.STATUS_APPROVED
        else:
            change.status = ChangeRequest.STATUS_REJECTED
        change.decided_by = request.employee
        change.decided_at = timezone.now()
        change.comment = form.cleaned_data["comment"]
        change.save()
    audit.log(request, UPDATE, change, description=f"Change request {change.status}")
    notify(
        [change.employee.email],
        f"Your change request was {change.status}",
        f"HR has {change.status} your request to change your personal details.",
    )
    messages.success(request, f"Request {change.status}.")
    return redirect("people:change_requests")


@perms.employee_required
def contact_add(request, pk):
    employee = _employee_or_403(request, pk, lambda me, e: perms.is_self(me, e) or perms.is_hr_for(me, e))
    form = EmergencyContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        contact = form.save(commit=False)
        contact.employee = employee
        contact.save()
        audit.log(request, CREATE, contact, description="Added emergency contact")
        return redirect("people:detail", pk=employee.pk)
    return render(request, "people/form.html", {"form": form, "title": "Add emergency contact", "employee": employee})


@perms.employee_required
@require_POST
def contact_delete(request, pk):
    contact = get_object_or_404(EmergencyContact, pk=pk)
    if not (perms.is_self(request.employee, contact.employee) or perms.is_hr_for(request.employee, contact.employee)):
        raise PermissionDenied
    audit.log(request, DELETE, contact, description="Removed emergency contact")
    contact.delete()
    return redirect("people:detail", pk=contact.employee_id)


@perms.employee_required
def job_change_add(request, pk):
    employee = _employee_or_403(request, pk, perms.can_manage_file)
    form = JobChangeForm(request.POST or None, initial={"job_title": employee.job_title})
    if request.method == "POST" and form.is_valid():
        change = form.save(commit=False)
        change.employee = employee
        change.recorded_by = request.employee
        change.save()
        audit.log(request, CREATE, change, description="Added job history entry")
        return redirect("people:detail", pk=employee.pk)
    return render(request, "people/form.html", {"form": form, "title": "Add job history entry", "employee": employee})


@perms.employee_required
def document_upload(request, pk):
    employee = _employee_or_403(request, pk, perms.can_manage_file)
    form = DocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.employee = employee
        document.uploaded_by = request.employee
        document.original_filename = os.path.basename(request.FILES["file"].name)[:255]
        document.save()
        audit.log(request, CREATE, document, description=f"Uploaded document '{document.title}'")
        messages.success(request, "Document uploaded.")
        return redirect("people:detail", pk=employee.pk)
    return render(
        request,
        "people/form.html",
        {"form": form, "title": f"Upload document for {employee}", "employee": employee, "multipart": True},
    )


@perms.employee_required
def document_download(request, pk):
    document = get_object_or_404(Document.objects.select_related("employee__entity"), pk=pk)
    me = request.employee
    allowed = perms.is_hr_for(me, document.employee) or (
        perms.is_self(me, document.employee) and document.visible_to_employee
    )
    if not allowed:
        raise PermissionDenied
    audit.log(request, AuditEvent.ACTION_DOWNLOAD, document, description=f"Downloaded '{document.title}'")
    return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_filename or "document")


@perms.employee_required
@require_POST
def document_delete(request, pk):
    document = get_object_or_404(Document, pk=pk)
    if not perms.is_hr_for(request.employee, document.employee):
        raise PermissionDenied
    audit.log(request, DELETE, document, description=f"Deleted document '{document.title}'")
    document.file.delete(save=False)
    document.delete()
    messages.success(request, "Document deleted.")
    return redirect("people:detail", pk=document.employee_id)


@perms.employee_required
def export_my_data(request):
    """GDPR right of access: everything the portal holds about the signed-in employee, as JSON."""
    from .export import employee_data

    employee = request.employee
    audit.log(request, AuditEvent.ACTION_EXPORT, employee, description="Exported own data")
    content = json.dumps(employee_data(employee), cls=DjangoJSONEncoder, indent=2)
    response = HttpResponse(content, content_type="application/json")
    response["Content-Disposition"] = f'attachment; filename="my-data-{timezone.localdate()}.json"'
    return response
