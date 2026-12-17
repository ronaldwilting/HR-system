"""Leave: types per entity, public holidays, yearly balances and requests. All amounts are in hours."""

from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.utils import timezone

from core.models import Employee, Entity


class LeaveType(models.Model):
    ENTITLEMENT_STATUTORY = "statutory"
    ENTITLEMENT_CONTRACT_EXTRA = "contract_extra"
    ENTITLEMENT_NONE = "none"
    ENTITLEMENT_CHOICES = [
        (ENTITLEMENT_STATUTORY, "Statutory: entity's leave weeks × contract hours"),
        (ENTITLEMENT_CONTRACT_EXTRA, "Contract extra: employee's extra leave hours"),
        (ENTITLEMENT_NONE, "None: no yearly entitlement (e.g. special or unpaid leave)"),
    ]

    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="leave_types")
    name = models.CharField(max_length=100)
    entitlement = models.CharField(max_length=20, choices=ENTITLEMENT_CHOICES, default=ENTITLEMENT_STATUTORY)
    deducts_from_balance = models.BooleanField(
        default=True, help_text="Off for leave that does not use up a balance, such as special or unpaid leave."
    )
    carry_over_max_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Most hours that move to next year. Empty means everything left over carries over.",
    )
    carry_over_expiry_months = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=(
            "Carried-over hours expire this many months into the new year. "
            "Netherlands statutory: 6 (1 July). Netherlands extra leave: 60 (5 years). Empty means no expiry."
        ),
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["entity", "sort_order", "name"]
        unique_together = [("entity", "name")]

    def __str__(self):
        return f"{self.name} ({self.entity})"


class PublicHoliday(models.Model):
    """Days off for everyone in a country. Never deducted from leave. Import with `manage.py import_public_holidays`."""

    country = models.CharField(max_length=2, choices=Entity.COUNTRY_CHOICES)
    date = models.DateField()
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["date"]
        unique_together = [("country", "date")]

    def __str__(self):
        return f"{self.date} {self.name} ({self.country})"


class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="balances")
    year = models.PositiveIntegerField()
    entitlement_hours = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0"))
    carried_over_hours = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0"))
    carried_over_expires_on = models.DateField(null=True, blank=True)
    adjustment_hours = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal("0"), help_text="Manual correction by HR, plus or minus."
    )
    adjustment_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-year", "leave_type__sort_order"]
        unique_together = [("employee", "leave_type", "year")]

    def __str__(self):
        return f"{self.employee} {self.leave_type.name} {self.year}"

    def _requests(self, statuses):
        return LeaveRequest.objects.filter(
            employee=self.employee, leave_type=self.leave_type, start_date__year=self.year, status__in=statuses
        )

    @property
    def taken_hours(self):
        return self._requests([LeaveRequest.STATUS_APPROVED]).aggregate(t=Sum("hours"))["t"] or Decimal("0")

    @property
    def pending_hours(self):
        return self._requests([LeaveRequest.STATUS_PENDING]).aggregate(t=Sum("hours"))["t"] or Decimal("0")

    @property
    def usable_carried_over_hours(self):
        """
        Carried-over hours are used first. Once they expire, only the part that was
        already used before the expiry date still counts.
        """
        expiry = self.carried_over_expires_on
        if not expiry or timezone.localdate() <= expiry:
            return self.carried_over_hours
        used_before_expiry = (
            self._requests([LeaveRequest.STATUS_APPROVED])
            .filter(start_date__lte=expiry)
            .aggregate(t=Sum("hours"))["t"]
            or Decimal("0")
        )
        return min(self.carried_over_hours, used_before_expiry)

    @property
    def total_hours(self):
        return self.entitlement_hours + self.usable_carried_over_hours + self.adjustment_hours

    @property
    def remaining_hours(self):
        return self.total_hours - self.taken_hours

    @property
    def available_hours(self):
        """Remaining minus what is still waiting for approval."""
        return self.remaining_hours - self.pending_hours


class LeaveRequest(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="requests")
    start_date = models.DateField()
    end_date = models.DateField()
    hours = models.DecimalField(max_digits=6, decimal_places=2)
    comment = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    requested_at = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.employee} {self.leave_type.name} {self.start_date}–{self.end_date}"

    @property
    def is_open(self):
        return self.status == self.STATUS_PENDING

    @property
    def can_be_cancelled(self):
        return self.status == self.STATUS_PENDING or (
            self.status == self.STATUS_APPROVED and self.start_date > timezone.localdate()
        )
