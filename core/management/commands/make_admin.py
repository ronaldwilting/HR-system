"""
Gives a person the technical admin role (access to /system/ and the audit log).
The person must sign in once with Microsoft 365 first.

    python manage.py make_admin someone@example.com
    python manage.py make_admin someone@example.com --remove
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Grant or remove the admin role for a user who has signed in before."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--remove", action="store_true")

    def handle(self, email, remove, **options):
        User = get_user_model()
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user is None:
            raise CommandError("No user with that email. They must sign in once with Microsoft 365 first.")
        user.is_staff = user.is_superuser = not remove
        user.save(update_fields=["is_staff", "is_superuser"])
        self.stdout.write(self.style.SUCCESS(f"Admin role {'removed from' if remove else 'given to'} {email}."))
