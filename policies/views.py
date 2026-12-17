import os

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core import audit
from core import permissions as perms
from core.models import AuditEvent, Entity
from people.forms import validate_upload

from .models import Acknowledgement, Policy, PolicyVersion, status_for
from .services import send_reminders

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class PolicyForm(forms.ModelForm):
    class Meta:
        model = Policy
        fields = ["title", "entities", "requires_signature", "is_active"]
        widgets = {"entities": forms.CheckboxSelectMultiple}
        labels = {"entities": "Audience"}


class VersionForm(forms.ModelForm):
    class Meta:
        model = PolicyVersion
        fields = ["version", "effective_date", "summary_of_changes", "body", "file"]
        widgets = {"effective_date": DATE_INPUT, "body": forms.Textarea(attrs={"rows": 12})}

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        return validate_upload(uploaded) if uploaded else uploaded

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("body") and not cleaned.get("file"):
            raise forms.ValidationError("Add the policy text or attach a file.")
        return cleaned


def _in_audience(employee, policy):
    return Policy.objects.for_employee(employee).filter(pk=policy.pk).exists()


@perms.employee_required
def my_policies(request):
    me = request.employee
    rows = []
    for policy in Policy.objects.for_employee(me):
        version = policy.current_version
        if version:
            rows.append((policy, version, status_for(me, version)))
    return render(request, "policies/my_policies.html", {"rows": rows})


@perms.employee_required
def read_policy(request, pk):
    me = request.employee
    policy = get_object_or_404(Policy, pk=pk)
    if not (_in_audience(me, policy) or perms.is_hr(me)):
        raise PermissionDenied
    version = policy.current_version
    if version is None:
        raise Http404
    ack = None
    if _in_audience(me, policy):
        ack, _ = Acknowledgement.objects.get_or_create(employee=me, version=version)
        if ack.read_at is None:
            ack.read_at = timezone.now()
            ack.save(update_fields=["read_at"])
    return render(request, "policies/read.html", {"policy": policy, "version": version, "ack": ack})


@perms.employee_required
def version_file(request, pk):
    version = get_object_or_404(PolicyVersion.objects.select_related("policy"), pk=pk)
    me = request.employee
    if not (_in_audience(me, version.policy) or perms.is_hr(me)) or not version.file:
        raise PermissionDenied
    ack = Acknowledgement.objects.filter(employee=me, version=version).first()
    if ack and ack.read_at is None:
        ack.read_at = timezone.now()
        ack.save(update_fields=["read_at"])
    return FileResponse(version.file.open("rb"), filename=version.original_filename or "policy")


@perms.employee_required
@require_POST
def sign_policy(request, pk):
    version = get_object_or_404(PolicyVersion.objects.select_related("policy"), pk=pk)
    me = request.employee
    if not _in_audience(me, version.policy):
        raise PermissionDenied
    if version != version.policy.current_version:
        messages.error(request, "A newer version of this policy has been published. Please read that one.")
        return redirect("policies:read", pk=version.policy_id)
    now = timezone.now()
    ack, _ = Acknowledgement.objects.get_or_create(employee=me, version=version, defaults={"read_at": now})
    if ack.signed_at is None:
        ack.read_at = ack.read_at or now
        ack.signed_at = now
        ack.save(update_fields=["read_at", "signed_at"])
        audit.log(request, AuditEvent.ACTION_CREATE, ack, description=f"Signed {version}")
    messages.success(request, f"Thank you. You signed {version.policy.title} version {version.version}.")
    return redirect("policies:mine")


@perms.hr_required
def manage(request):
    rows = []
    hr_entities = perms.hr_entity_ids(request.employee)
    for policy in Policy.objects.prefetch_related("entities"):
        version = policy.current_version
        audience = policy.audience().filter(entity_id__in=hr_entities)
        done = 0
        if version:
            acks = Acknowledgement.objects.filter(version=version, employee__in=audience).select_related("version__policy")
            done = sum(1 for ack in acks if ack.is_complete)
        rows.append({"policy": policy, "version": version, "audience": audience.count(), "done": done})
    return render(request, "policies/manage.html", {"rows": rows})


@perms.hr_required
def create_policy(request):
    policy_form = PolicyForm(request.POST or None, prefix="p")
    version_form = VersionForm(request.POST or None, request.FILES or None, prefix="v", initial={"version": "1.0"})
    policy_form.fields["entities"].queryset = Entity.objects.all()
    if request.method == "POST" and policy_form.is_valid() and version_form.is_valid():
        with transaction.atomic():
            policy = policy_form.save()
            _save_version(request, version_form, policy)
        messages.success(request, "Policy published.")
        return redirect("policies:status", pk=policy.pk)
    return render(
        request, "policies/edit.html", {"forms": [policy_form, version_form], "title": "New policy"}
    )


def _save_version(request, form, policy):
    version = form.save(commit=False)
    version.policy = policy
    version.published_by = request.employee
    uploaded = request.FILES.get(form.add_prefix("file"))
    if uploaded:
        version.original_filename = os.path.basename(uploaded.name)[:255]
    version.save()
    audit.log(request, AuditEvent.ACTION_CREATE, version, object_type="policy version", description=f"Published {version}")
    return version


@perms.hr_required
def new_version(request, pk):
    policy = get_object_or_404(Policy, pk=pk)
    policy_form = PolicyForm(request.POST or None, instance=policy, prefix="p")
    version_form = VersionForm(request.POST or None, request.FILES or None, prefix="v")
    if request.method == "POST" and policy_form.is_valid() and version_form.is_valid():
        with transaction.atomic():
            policy_form.save()
            _save_version(request, version_form, policy)
        messages.success(request, "New version published. Everyone in the audience is asked to read and sign it.")
        return redirect("policies:status", pk=policy.pk)
    return render(
        request,
        "policies/edit.html",
        {"forms": [policy_form, version_form], "title": f"New version of {policy.title}", "policy": policy},
    )


@perms.employee_required
def policy_status(request, pk):
    """Who has read and signed the current version: HR sees their entities, managers their team."""
    me = request.employee
    policy = get_object_or_404(Policy, pk=pk)
    version = policy.current_version
    audience = policy.audience().select_related("entity")
    if perms.is_hr(me):
        audience = audience.filter(entity_id__in=perms.hr_entity_ids(me))
    elif perms.is_manager(me):
        audience = audience.filter(manager=me)
    else:
        raise PermissionDenied
    rows = []
    for employee in audience:
        ack = Acknowledgement.objects.filter(employee=employee, version=version).first() if version else None
        rows.append((employee, ack))
    return render(
        request,
        "policies/status.html",
        {"policy": policy, "version": version, "rows": rows, "as_hr": perms.is_hr(me)},
    )


@perms.hr_required
@require_POST
def remind(request, pk):
    policy = get_object_or_404(Policy, pk=pk)
    count = send_reminders(policy, entity_ids=perms.hr_entity_ids(request.employee), force=True)
    messages.success(request, f"Reminder sent to {count} employee(s).")
    return redirect("policies:status", pk=policy.pk)
