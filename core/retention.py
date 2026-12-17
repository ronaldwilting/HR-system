"""
Retention: delete or anonymise data of leavers once the entity's retention period
has passed. Periods are set per entity (system settings). The defaults are
proposals that HR or legal counsel must confirm before automatic deletion is
switched on (RETENTION_AUTO_DELETE=true).
"""

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from .models import AuditEvent, Employee, add_years


@dataclass
class RetentionReport:
    actions: list = field(default_factory=list)

    def add(self, employee, what, count):
        if count:
            self.actions.append(f"{employee.full_name} (#{employee.pk}): {what}: {count}")


def _expired(end_date, years, today):
    return add_years(end_date, years) < today


def apply_retention(apply=False, today=None):
    """
    Work through every leaver. With ``apply=False`` nothing is deleted and the
    report lists what would be removed.
    """
    from leave.models import LeaveBalance, LeaveRequest
    from people.models import ChangeRequest, Document, EmergencyContact, JobChange, PersonalDetails
    from policies.models import Acknowledgement
    from sickness.models import Absence

    today = today or timezone.localdate()
    report = RetentionReport()
    leavers = Employee.objects.filter(end_date__isnull=False, end_date__lt=today, anonymised_at__isnull=True)
    for employee in leavers.select_related("entity"):
        entity, end = employee.entity, employee.end_date
        with transaction.atomic():
            # Documents: a fixed date wins; otherwise payroll documents and other documents have their own period.
            for document in Document.objects.filter(employee=employee):
                if document.retain_until:
                    expired = document.retain_until < today
                elif document.document_type in Document.PAYROLL_TYPES:
                    expired = _expired(end, entity.retention_payroll_documents_years, today)
                else:
                    expired = _expired(end, entity.retention_personnel_file_years, today)
                if expired:
                    report.add(employee, f"document '{document.title}'", 1)
                    if apply:
                        document.file.delete(save=False)
                        document.delete()

            if _expired(end, entity.retention_sickness_years, today):
                absences = Absence.objects.filter(employee=employee)
                report.add(employee, "sickness records", absences.count())
                if apply:
                    absences.delete()

            if _expired(end, entity.retention_policy_signatures_years, today):
                acks = Acknowledgement.objects.filter(employee=employee)
                report.add(employee, "policy acknowledgements", acks.count())
                if apply:
                    acks.delete()

            if _expired(end, entity.retention_personnel_file_years, today):
                for model, label in [
                    (PersonalDetails, "personal details"),
                    (EmergencyContact, "emergency contacts"),
                    (JobChange, "job history entries"),
                    (ChangeRequest, "change requests"),
                    (LeaveRequest, "leave requests"),
                    (LeaveBalance, "leave balances"),
                ]:
                    rows = model.objects.filter(employee=employee)
                    report.add(employee, label, rows.count())
                    if apply:
                        rows.delete()

            longest = max(
                entity.retention_personnel_file_years,
                entity.retention_sickness_years,
                entity.retention_payroll_documents_years,
                entity.retention_policy_signatures_years,
            )
            if _expired(end, longest, today) and not Document.objects.filter(employee=employee).exists():
                report.add(employee, "anonymise employee record", 1)
                if apply:
                    _anonymise(employee)
    return report


def _anonymise(employee):
    label = f"Former employee #{employee.pk}"
    user = employee.user
    employee.first_name = "Former employee"
    employee.last_name = f"#{employee.pk}"
    employee.email = f"removed-{employee.pk}@invalid.example"
    employee.job_title = ""
    employee.manager = None
    employee.user = None
    employee.anonymised_at = timezone.now()
    employee.save()
    employee.hr_for_entities.clear()
    employee.direct_reports.update(manager=None)
    if user is not None:
        AuditEvent.objects.filter(actor=user).update(actor_name=label)
        user.delete()
    # The audit trail itself stays, but without the person's name.
    AuditEvent.objects.filter(subject=employee).update(subject_name=label)
    AuditEvent.objects.create(
        actor=None,
        actor_name="system",
        action=AuditEvent.ACTION_DELETE,
        object_type="employee",
        object_id=str(employee.pk),
        subject=employee,
        subject_name=label,
        description="Retention period ended: personal data removed and record anonymised",
    )
