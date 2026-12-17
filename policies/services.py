from datetime import timedelta

from django.utils import timezone

from core.notify import notify

from .models import Acknowledgement, Policy


def outstanding_employees(policy, entity_ids=None):
    version = policy.current_version
    if version is None:
        return None, []
    audience = policy.audience()
    if entity_ids is not None:
        audience = audience.filter(entity_id__in=entity_ids)
    outstanding = []
    for employee in audience:
        ack = Acknowledgement.objects.filter(employee=employee, version=version).first()
        if ack is None or not ack.is_complete:
            outstanding.append((employee, ack))
    return version, outstanding


def send_reminders(policy, entity_ids=None, force=False, min_days_between=7):
    """
    Email everyone who has not yet read or signed the current version.
    Without ``force``, nobody gets more than one reminder per ``min_days_between`` days.
    Returns the number of reminders sent.
    """
    version, outstanding = outstanding_employees(policy, entity_ids)
    now = timezone.now()
    sent = 0
    for employee, ack in outstanding:
        if ack is None:
            ack = Acknowledgement.objects.create(employee=employee, version=version)
        if not force and ack.last_reminded_at and now - ack.last_reminded_at < timedelta(days=min_days_between):
            continue
        action = "read and sign" if policy.requires_signature else "read"
        notify(
            [employee.email],
            f"Please {action}: {policy.title}",
            f"Please {action} {policy.title} (version {version.version}) in the employee portal.",
        )
        ack.last_reminded_at = now
        ack.save(update_fields=["last_reminded_at"])
        sent += 1
    return sent


def send_all_reminders():
    return sum(send_reminders(policy) for policy in Policy.objects.filter(is_active=True))
