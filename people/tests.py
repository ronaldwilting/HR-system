import json

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import AuditEvent
from core.testing import make_employee, make_entities

from .models import ChangeRequest, Document, PersonalDetails


class PersonnelFileTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.hr = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.manager = make_employee(self.nl, "Mark")
        self.alice = make_employee(self.nl, "Alice", manager=self.manager)
        self.bob = make_employee(self.uk, "Bob")
        PersonalDetails.objects.create(employee=self.alice, city="Utrecht", bank_account_number="NL00BANK0123456789")

    def test_employee_sees_own_full_file(self):
        self.client.force_login(self.alice.user)
        response = self.client.get(reverse("people:detail", args=[self.alice.pk]))
        self.assertContains(response, "NL00BANK0123456789")

    def test_manager_does_not_see_personal_details(self):
        self.client.force_login(self.manager.user)
        response = self.client.get(reverse("people:detail", args=[self.alice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "NL00BANK0123456789")
        self.assertNotContains(response, "Utrecht")

    def test_other_employee_is_refused(self):
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("people:detail", args=[self.alice.pk])).status_code, 403)

    def test_viewing_a_file_is_audited(self):
        self.client.force_login(self.hr.user)
        self.client.get(reverse("people:detail", args=[self.alice.pk]))
        event = AuditEvent.objects.filter(subject=self.alice, action=AuditEvent.ACTION_VIEW).latest("timestamp")
        self.assertEqual(event.actor, self.hr.user)

    def test_hr_of_other_entity_is_refused(self):
        uk_hr = make_employee(self.uk, "Uma", hr_for=[self.uk])
        self.client.force_login(uk_hr.user)
        self.assertEqual(self.client.get(reverse("people:detail", args=[self.alice.pk])).status_code, 403)

    def test_change_request_flow(self):
        self.client.force_login(self.alice.user)
        response = self.client.post(
            reverse("people:request_change"),
            {"city": "Amsterdam", "bank_account_number": "NL00BANK0123456789", "country": ""},
        )
        self.assertRedirects(response, reverse("people:my_file"), fetch_redirect_response=False)
        change = ChangeRequest.objects.get(employee=self.alice)
        self.assertEqual(change.changes["city"], {"old": "Utrecht", "new": "Amsterdam"})
        # Not applied until HR approves.
        self.assertEqual(PersonalDetails.objects.get(employee=self.alice).city, "Utrecht")

        self.client.force_login(self.hr.user)
        self.client.post(reverse("people:change_request_decide", args=[change.pk]), {"decision": "approve"})
        self.assertEqual(PersonalDetails.objects.get(employee=self.alice).city, "Amsterdam")
        change.refresh_from_db()
        self.assertEqual(change.status, ChangeRequest.STATUS_APPROVED)
        self.assertTrue(any("approved" in m.subject for m in mail.outbox))

    def test_hr_creates_employee_only_in_own_entity(self):
        self.client.force_login(self.hr.user)
        data = {
            "first_name": "New",
            "last_name": "Starter",
            "email": "New.Starter@example.com",
            "entity": self.uk.pk,
            "start_date": "2027-01-01",
            "contract_hours_per_week": "40",
            "extra_leave_hours_per_year": "0",
        }
        response = self.client.post(reverse("people:create"), data)
        self.assertEqual(response.status_code, 200)  # form error: not HR for the UK entity
        data["entity"] = self.nl.pk
        response = self.client.post(reverse("people:create"), data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.nl.employees.filter(email="new.starter@example.com").exists())

    def test_document_upload_and_download_permissions(self):
        self.client.force_login(self.hr.user)
        upload = SimpleUploadedFile("contract.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        response = self.client.post(
            reverse("people:document_upload", args=[self.alice.pk]),
            {"title": "Contract", "document_type": "contract", "file": upload, "visible_to_employee": ""},
        )
        self.assertEqual(response.status_code, 302)
        document = Document.objects.get(employee=self.alice)
        self.assertEqual(self.client.get(reverse("people:document_download", args=[document.pk])).status_code, 200)
        # Hidden from the employee, and never visible to the manager.
        self.client.force_login(self.alice.user)
        self.assertEqual(self.client.get(reverse("people:document_download", args=[document.pk])).status_code, 403)
        self.client.force_login(self.manager.user)
        self.assertEqual(self.client.get(reverse("people:document_download", args=[document.pk])).status_code, 403)

    def test_disallowed_file_type_is_rejected(self):
        self.client.force_login(self.hr.user)
        upload = SimpleUploadedFile("script.exe", b"MZ", content_type="application/octet-stream")
        response = self.client.post(
            reverse("people:document_upload", args=[self.alice.pk]),
            {"title": "Bad", "document_type": "other", "file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.exists())

    def test_export_my_data(self):
        self.client.force_login(self.alice.user)
        response = self.client.get(reverse("people:export"))
        data = json.loads(response.content)
        self.assertEqual(data["employee"]["email"], "alice@example.com")
        self.assertEqual(data["personal_details"]["city"], "Utrecht")
