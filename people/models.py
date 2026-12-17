"""Personnel files: personal details, emergency contacts, job history, documents and change requests."""

import os
import uuid

from django.db import models
from django.utils import timezone

from core.models import Employee


class PersonalDetails(models.Model):
    """Restricted to the employee and HR. Managers never see these fields."""

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name="personal_details")
    date_of_birth = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    personal_email = models.EmailField(blank=True)
    address_line_1 = models.CharField(max_length=200, blank=True)
    address_line_2 = models.CharField(max_length=200, blank=True)
    postcode = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True)
    bank_account_holder = models.CharField(max_length=200, blank=True)
    bank_account_number = models.CharField(max_length=50, blank=True, help_text="IBAN, or UK sort code and account number.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "personal details"

    def __str__(self):
        return f"Personal details of {self.employee}"

    # Fields an employee may ask to change through a change request.
    EDITABLE_FIELDS = [
        "date_of_birth",
        "phone",
        "personal_email",
        "address_line_1",
        "address_line_2",
        "postcode",
        "city",
        "country",
        "bank_account_holder",
        "bank_account_number",
    ]


class EmergencyContact(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="emergency_contacts")
    name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.name} ({self.relationship})"


class JobChange(models.Model):
    """Job history: one row per change of role or hours."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="job_history")
    effective_date = models.DateField()
    job_title = models.CharField(max_length=150)
    contract_hours_per_week = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(Employee, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-effective_date"]

    def __str__(self):
        return f"{self.effective_date}: {self.job_title}"


def document_upload_path(instance, filename):
    # Random file name: the original name may contain personal data.
    extension = os.path.splitext(filename)[1].lower()[:10]
    return f"documents/{instance.employee_id}/{uuid.uuid4().hex}{extension}"


class Document(models.Model):
    TYPE_CONTRACT = "contract"
    TYPE_ID_CHECK = "id_check"
    TYPE_CERTIFICATE = "certificate"
    TYPE_PAYROLL = "payroll"
    TYPE_FIT_NOTE = "fit_note"
    TYPE_OTHER = "other"
    TYPE_CHOICES = [
        (TYPE_CONTRACT, "Contract"),
        (TYPE_ID_CHECK, "ID / right to work check"),
        (TYPE_CERTIFICATE, "Certificate or diploma"),
        (TYPE_PAYROLL, "Payroll document"),
        (TYPE_FIT_NOTE, "Fit note"),
        (TYPE_OTHER, "Other"),
    ]
    # Document types kept for the payroll / tax retention period instead of the personnel file period.
    PAYROLL_TYPES = {TYPE_CONTRACT, TYPE_ID_CHECK, TYPE_PAYROLL}

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=200)
    document_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    file = models.FileField(upload_to=document_upload_path)
    original_filename = models.CharField(max_length=255, editable=False)
    uploaded_by = models.ForeignKey(Employee, null=True, on_delete=models.SET_NULL, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    visible_to_employee = models.BooleanField(default=True)
    retain_until = models.DateField(
        null=True,
        blank=True,
        help_text="Optional fixed deletion date. Otherwise the entity's retention rules apply after employment ends.",
    )

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.title


class ChangeRequest(models.Model):
    """An employee's request to change their personal details. HR approves or rejects it."""

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [(STATUS_PENDING, "Pending"), (STATUS_APPROVED, "Approved"), (STATUS_REJECTED, "Rejected")]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="change_requests")
    requested_at = models.DateTimeField(default=timezone.now)
    changes = models.JSONField(help_text='{"field": {"old": ..., "new": ...}}')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    decided_by = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"Change request {self.pk} for {self.employee}"

    def field_labels(self):
        rows = []
        for field, values in self.changes.items():
            label = PersonalDetails._meta.get_field(field).verbose_name.capitalize()
            rows.append((label, values.get("old") or "", values.get("new") or ""))
        return rows
