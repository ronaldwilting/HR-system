"""Versioned policies and per-version read and signed tracking."""

import os
import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import Employee, Entity


class PolicyQuerySet(models.QuerySet):
    def for_employee(self, employee):
        """Policies whose audience includes this employee's entity (no entities chosen means everyone)."""
        return self.filter(is_active=True).filter(Q(entities__isnull=True) | Q(entities=employee.entity)).distinct()


class Policy(models.Model):
    title = models.CharField(max_length=200)
    entities = models.ManyToManyField(
        Entity, blank=True, related_name="policies", help_text="Who must read it. Leave empty for all entities."
    )
    requires_signature = models.BooleanField(
        default=True, help_text="If off, employees only need to open it; it is then tracked as read."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    objects = PolicyQuerySet.as_manager()

    class Meta:
        ordering = ["title"]
        verbose_name_plural = "policies"

    def __str__(self):
        return self.title

    @property
    def current_version(self):
        today = timezone.localdate()
        return self.versions.filter(effective_date__lte=today).order_by("-effective_date", "-id").first()

    def audience(self):
        employees = Employee.objects.current()
        entity_ids = list(self.entities.values_list("id", flat=True))
        if entity_ids:
            employees = employees.filter(entity_id__in=entity_ids)
        return employees


def policy_upload_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()[:10]
    return f"policies/{instance.policy_id}/{uuid.uuid4().hex}{extension}"


class PolicyVersion(models.Model):
    """A published version. Publishing a new version asks everyone to read and sign again."""

    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name="versions")
    version = models.CharField(max_length=20, help_text="For example 1.0 or 2026-1.")
    effective_date = models.DateField(default=timezone.localdate)
    summary_of_changes = models.CharField(max_length=500, blank=True)
    body = models.TextField(blank=True, help_text="Policy text. Optional if a file is attached.")
    file = models.FileField(upload_to=policy_upload_path, blank=True)
    original_filename = models.CharField(max_length=255, blank=True, editable=False)
    published_by = models.ForeignKey(Employee, null=True, on_delete=models.SET_NULL, related_name="+")
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-effective_date", "-id"]
        unique_together = [("policy", "version")]

    def __str__(self):
        return f"{self.policy.title} v{self.version}"


class Acknowledgement(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="policy_acknowledgements")
    version = models.ForeignKey(PolicyVersion, on_delete=models.CASCADE, related_name="acknowledgements")
    read_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    last_reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("employee", "version")]

    def __str__(self):
        return f"{self.employee} – {self.version}"

    @property
    def is_complete(self):
        if self.version.policy.requires_signature:
            return self.signed_at is not None
        return self.read_at is not None


def status_for(employee, version):
    """'signed', 'read' or 'outstanding' for one employee and policy version."""
    ack = Acknowledgement.objects.filter(employee=employee, version=version).first()
    if ack is None or ack.read_at is None:
        return "outstanding"
    if ack.signed_at:
        return "signed"
    return "read" if not version.policy.requires_signature else "read_not_signed"
