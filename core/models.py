"""
Core data: legal entities, employees and the audit log.

Every employee belongs to exactly one Entity. The entity's country decides
which leave, sickness and retention rules apply.
"""

import datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone


class Entity(models.Model):
    COUNTRY_NL = "NL"
    COUNTRY_GB = "GB"
    COUNTRY_CHOICES = [(COUNTRY_NL, "Netherlands"), (COUNTRY_GB, "United Kingdom")]

    name = models.CharField(max_length=100, unique=True)
    country = models.CharField(max_length=2, choices=COUNTRY_CHOICES)
    hr_email = models.EmailField(
        blank=True, help_text="Shared HR address that receives notifications for this entity."
    )

    # Leave
    statutory_leave_weeks = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        help_text=(
            "Annual statutory leave in weeks of the employee's contract hours. "
            "Netherlands: 4. UK: 5.6 weeks includes bank holidays; because the portal "
            "never deducts public holidays from leave, enter 4 here for the UK."
        ),
    )

    # Sickness
    fit_note_after_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="UK: a fit note is needed after this many calendar days (7). Leave empty for none.",
    )
    occupational_health_email = models.EmailField(
        blank=True,
        help_text="Netherlands: occupational health service (arbodienst) to notify of sickness reports.",
    )

    # Retention, in years after employment ends. Defaults are proposals:
    # confirm them with HR or legal counsel before go-live.
    retention_personnel_file_years = models.PositiveIntegerField(default=2)
    retention_sickness_years = models.PositiveIntegerField(default=2)
    retention_payroll_documents_years = models.PositiveIntegerField(default=7)
    retention_policy_signatures_years = models.PositiveIntegerField(default=2)

    class Meta:
        verbose_name_plural = "entities"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def is_netherlands(self):
        return self.country == self.COUNTRY_NL


class EmployeeQuerySet(models.QuerySet):
    def current(self):
        today = timezone.localdate()
        return self.filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=today), anonymised_at__isnull=True)


class Employee(models.Model):
    """
    One person working for one entity. The Microsoft 365 work email links the
    record to a sign-in: the first time someone signs in, their account is
    connected to the Employee with the same email.

    Roles:
    - employee: everybody with an Employee record
    - line manager: anyone who is the manager of at least one employee
    - HR: anyone with one or more entities in ``hr_for_entities``
    - admin: a technical role (Django superuser) with no access to personnel data
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="employee"
    )
    email = models.EmailField(unique=True, help_text="Microsoft 365 work email address.")
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    job_title = models.CharField(max_length=150, blank=True)
    entity = models.ForeignKey(Entity, on_delete=models.PROTECT, related_name="employees")
    manager = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="direct_reports"
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    contract_hours_per_week = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("40"))
    extra_leave_hours_per_year = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0"),
        help_text="Leave on top of the statutory minimum agreed in the contract (bovenwettelijk).",
    )
    hr_for_entities = models.ManyToManyField(
        Entity, blank=True, related_name="hr_staff", help_text="Gives this person the HR role for these entities."
    )
    anonymised_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = EmployeeQuerySet.as_manager()

    class Meta:
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_current(self):
        return self.anonymised_at is None and (self.end_date is None or self.end_date >= timezone.localdate())

    @property
    def hours_per_day(self):
        """Average hours on a working day, assuming a five-day week."""
        return (self.contract_hours_per_week / Decimal(5)).quantize(Decimal("0.01"))


class AuditEvent(models.Model):
    """
    Append-only record of who viewed or changed personal data, and when.

    Rows cannot be edited or deleted through the application. The actor's name
    is copied in so the trail survives if the user account is later removed.
    """

    ACTION_VIEW = "view"
    ACTION_CREATE = "create"
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_DOWNLOAD = "download"
    ACTION_EXPORT = "export"
    ACTION_LOGIN = "login"
    ACTION_CHOICES = [
        (ACTION_VIEW, "Viewed"),
        (ACTION_CREATE, "Created"),
        (ACTION_UPDATE, "Changed"),
        (ACTION_DELETE, "Deleted"),
        (ACTION_DOWNLOAD, "Downloaded"),
        (ACTION_EXPORT, "Exported"),
        (ACTION_LOGIN, "Signed in"),
    ]

    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    actor_name = models.CharField(max_length=200)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=64, blank=True)
    subject = models.ForeignKey(
        Employee,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
        help_text="The employee whose data this event is about.",
    )
    subject_name = models.CharField(max_length=200, blank=True)
    description = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.actor_name} {self.action} {self.object_type} {self.object_id}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionDenied("Audit events cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Audit events cannot be deleted.")


def add_months(day: datetime.date, months: int) -> datetime.date:
    """Add whole months to a date, clamping to the end of shorter months."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    for candidate_day in (day.day, 30, 29, 28):
        try:
            return day.replace(year=year, month=month, day=candidate_day)
        except ValueError:
            continue
    raise ValueError("Invalid date")


def add_years(day: datetime.date, years: int) -> datetime.date:
    return add_months(day, years * 12)
