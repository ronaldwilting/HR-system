from django.core.management.base import BaseCommand

from policies.services import send_all_reminders


class Command(BaseCommand):
    help = "Remind employees about policies they have not read or signed (at most once a week each)."

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS(f"Sent {send_all_reminders()} reminders."))
