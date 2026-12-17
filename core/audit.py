"""Helpers to write the audit log. Call ``log`` from every view that shows or changes personal data."""

from .models import AuditEvent, Employee


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")
    # Azure adds the port to the forwarded address ("1.2.3.4:5678").
    if ip and ip.count(":") == 1:
        ip = ip.split(":")[0]
    return ip or None


def log(request, action, obj=None, subject=None, description="", user=None, object_type=None):
    """
    Record one audit event.

    ``obj`` is the record that was touched; ``subject`` is the employee the data
    is about (worked out from ``obj`` when it has an ``employee`` attribute).
    """
    user = user or (request.user if request is not None and request.user.is_authenticated else None)
    if subject is None and obj is not None:
        if isinstance(obj, Employee):
            subject = obj
        else:
            subject = getattr(obj, "employee", None)
    if user is None:
        actor_name = "system"
    else:
        employee = getattr(user, "employee", None)
        actor_name = employee.full_name if employee else (user.get_username() or f"user {user.pk}")
    return AuditEvent.objects.create(
        actor=user,
        actor_name=actor_name,
        action=action,
        object_type=object_type or (obj._meta.verbose_name if obj is not None else ""),
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        subject=subject,
        subject_name=subject.full_name if subject else "",
        description=description[:500],
        ip_address=_client_ip(request),
    )
