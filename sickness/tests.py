import datetime
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from core.testing import make_employee, make_entities

from .models import Absence, ReturnToWorkNote


class SicknessTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.nl.occupational_health_email = "arbo@example.com"
        self.nl.save()
        self.hr = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.manager = make_employee(self.nl, "Mark")
        self.alice = make_employee(self.nl, "Alice", manager=self.manager)
        self.bob = make_employee(self.uk, "Bob")

    def test_report_and_recover(self):
        self.client.force_login(self.alice.user)
        response = self.client.post(reverse("sickness:mine"), {"start_date": datetime.date.today().isoformat()})
        self.assertRedirects(response, reverse("sickness:mine"), fetch_redirect_response=False)
        absence = Absence.objects.get(employee=self.alice)
        recipients = {address for message in mail.outbox for address in message.to}
        self.assertTrue({"mark@example.com", "hr-nl@example.com", "arbo@example.com"} <= recipients)

        self.client.post(reverse("sickness:recovered", args=[absence.pk]), {"end_date": datetime.date.today().isoformat()})
        absence.refresh_from_db()
        self.assertFalse(absence.is_open)

    def test_second_open_report_is_refused(self):
        Absence.objects.create(employee=self.alice, start_date=datetime.date.today())
        self.client.force_login(self.alice.user)
        self.client.post(reverse("sickness:mine"), {"start_date": datetime.date.today().isoformat()})
        self.assertEqual(Absence.objects.filter(employee=self.alice).count(), 1)

    def test_manager_sees_dates_but_not_notes(self):
        absence = Absence.objects.create(employee=self.alice, start_date=datetime.date(2027, 1, 4))
        ReturnToWorkNote.objects.create(absence=absence, author=self.hr, text="Confidential conversation")
        self.client.force_login(self.manager.user)
        response = self.client.get(reverse("sickness:detail", args=[absence.pk]))
        self.assertContains(response, "4 January 2027")
        self.assertNotContains(response, "Confidential conversation")
        self.client.force_login(self.hr.user)
        self.assertContains(self.client.get(reverse("sickness:detail", args=[absence.pk])), "Confidential conversation")

    def test_colleague_cannot_see_absence(self):
        absence = Absence.objects.create(employee=self.alice, start_date=datetime.date(2027, 1, 4))
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("sickness:detail", args=[absence.pk])).status_code, 403)

    def test_manager_reports_team_member_sick(self):
        self.client.force_login(self.manager.user)
        response = self.client.post(reverse("sickness:report_for", args=[self.alice.pk]), {"start_date": datetime.date.today().isoformat()})
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("sickness:report_for", args=[self.alice.pk])).status_code, 403)

    def test_uk_fit_note_after_seven_days(self):
        absence = Absence.objects.create(employee=self.bob, start_date=datetime.date(2027, 1, 1))
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2027, 1, 7)):
            self.assertFalse(absence.needs_fit_note)
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2027, 1, 8)):
            self.assertTrue(absence.needs_fit_note)

    def test_poortwachter_milestones_only_for_netherlands(self):
        nl_absence = Absence.objects.create(employee=self.alice, start_date=datetime.date(2027, 1, 4))
        milestones = nl_absence.poortwachter_milestones()
        self.assertEqual(milestones[0]["due"], datetime.date(2027, 2, 15))
        uk_absence = Absence.objects.create(employee=self.bob, start_date=datetime.date(2027, 1, 4))
        self.assertEqual(uk_absence.poortwachter_milestones(), [])

    def test_overview_pages(self):
        Absence.objects.create(employee=self.alice, start_date=datetime.date.today())
        for person in (self.manager, self.hr):
            self.client.force_login(person.user)
            self.assertContains(self.client.get(reverse("sickness:overview")), "Alice")
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("sickness:overview")).status_code, 403)
