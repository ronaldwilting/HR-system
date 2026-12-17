"""
Sign-in rules.

Only people with a current Employee record can sign in. The Microsoft 365
account is matched to the Employee on the work email address. A leaver whose
end date has passed is refused even if IT has not yet disabled their account.
"""

from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.shortcuts import render

from . import audit
from .models import AuditEvent, Employee


def _email_from(sociallogin):
    email = (sociallogin.user.email or "").strip().lower()
    if not email:
        for address in sociallogin.email_addresses:
            if address.email:
                return address.email.strip().lower()
    return email


class PortalSocialAccountAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        email = _email_from(sociallogin)
        employee = Employee.objects.current().filter(email=email).first() if email else None
        if employee is None:
            raise ImmediateHttpResponse(render(request, "core/no_access.html", {"email": email}, status=403))
        if not sociallogin.is_existing and employee.user_id:
            # The employee signed in before: attach this Microsoft account to their user.
            sociallogin.connect(request, employee.user)

    def is_open_for_signup(self, request, sociallogin):
        email = _email_from(sociallogin)
        return bool(email) and Employee.objects.current().filter(email=email).exists()


@receiver(user_logged_in)
def link_employee_on_login(sender, request, user, **kwargs):
    email = (user.email or "").strip().lower()
    employee = getattr(user, "employee", None)
    if employee is None and email:
        employee = Employee.objects.filter(email=email, user__isnull=True).first()
        if employee is not None:
            employee.user = user
            employee.save(update_fields=["user"])
    audit.log(request, AuditEvent.ACTION_LOGIN, user=user, subject=employee, object_type="session")
