"""
Sickness absence. Stores dates and status only: never a diagnosis or other
medical information. Return-to-work notes are visible to HR only.
"""

import datetime

from django.db import models
from django.utils import timezone

from core.models import Employee

# Netherlands, Gatekeeper Improvement Act (Wet verbetering poortwachter):
# key milestones for long-term sickness, counted in weeks from the first sick day.
POORTWACHTER_MILESTONES = [
    (6, "Problem analysis by the occupational health service (probleemanalyse)"),
    (8, "Action plan agreed with the employee (plan van aanpak)"),
    (42, "Report long-term sickness to UWV (ziekmelding UWV)"),
    (46, "First-year evaluation (eerstejaarsevaluatie)"),
    (91, "Reintegration report for the WIA application (re-integratieverslag)"),
]


class Absence(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="absences")
    start_date = models.DateField(help_text="First day of sickness.")
    end_date = models.DateField(null=True, blank=True, help_text="Last day of sickness. Empty while still sick.")
    reported_by = models.ForeignKey(Employee, null=True, on_delete=models.SET_NULL, related_name="+")
    reported_at = models.DateTimeField(default=timezone.now)
    recovery_reported_at = models.DateTimeField(null=True, blank=True)
    fit_note_received = models.BooleanField(default=False, help_text="UK: fit note received for absences over 7 days.")

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"Absence of {self.employee} from {self.start_date}"

    @property
    def is_open(self):
        return self.end_date is None

    @property
    def calendar_days(self):
        end = self.end_date or timezone.localdate()
        return max((end - self.start_date).days + 1, 0)

    @property
    def needs_fit_note(self):
        limit = self.employee.entity.fit_note_after_days
        return bool(limit) and self.calendar_days > limit and not self.fit_note_received

    def poortwachter_milestones(self):
        """Milestones for Dutch employees. Empty for other countries."""
        if not self.employee.entity.is_netherlands:
            return []
        today = timezone.localdate()
        rows = []
        for weeks, label in POORTWACHTER_MILESTONES:
            due = self.start_date + datetime.timedelta(weeks=weeks)
            if self.end_date and due > self.end_date:
                continue
            rows.append({"weeks": weeks, "label": label, "due": due, "overdue_or_due": due <= today})
        return rows


class ReturnToWorkNote(models.Model):
    """HR-only notes on the absence and the return to work. Do not record diagnoses."""

    absence = models.ForeignKey(Absence, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(Employee, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    text = models.TextField()

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Note on {self.absence}"

    @property
    def employee(self):
        return self.absence.employee
