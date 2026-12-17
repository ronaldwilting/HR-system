"""Plain-text notification emails. Keep them free of medical or other sensitive details."""

import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def notify(recipients, subject, body):
    recipients = sorted({r for r in recipients if r})
    if not recipients:
        return
    try:
        send_mail(
            subject=f"[Employee portal] {subject}",
            message=f"{body}\n\nOpen the portal: {settings.PORTAL_BASE_URL}\n",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=recipients,
            fail_silently=False,
        )
    except Exception:
        # A failed email must never block the action itself.
        logger.exception("Could not send notification %r", subject)
