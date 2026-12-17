import datetime

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from core.testing import make_employee, make_entities

from .models import Acknowledgement, Policy, PolicyVersion, status_for
from .services import send_all_reminders


class PolicyTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.hr = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.alice = make_employee(self.nl, "Alice", manager=self.hr)
        self.bob = make_employee(self.uk, "Bob")

    def _publish(self, title="Code of conduct", entities=(), version="1.0"):
        self.client.force_login(self.hr.user)
        data = {"p-title": title, "p-requires_signature": "on", "p-is_active": "on", "v-version": version,
                "v-effective_date": datetime.date.today().isoformat(), "v-body": "Be nice."}
        if entities:
            data["p-entities"] = [e.pk for e in entities]
        response = self.client.post(reverse("policies:create"), data)
        self.assertEqual(response.status_code, 302)
        return Policy.objects.get(title=title)

    def test_publish_read_and_sign(self):
        policy = self._publish()
        version = policy.current_version
        self.client.force_login(self.alice.user)
        self.client.get(reverse("policies:read", args=[policy.pk]))
        self.assertEqual(status_for(self.alice, version), "read_not_signed")
        self.client.post(reverse("policies:sign", args=[version.pk]))
        self.assertEqual(status_for(self.alice, version), "signed")

    def test_new_version_requires_signing_again(self):
        policy = self._publish()
        Acknowledgement.objects.create(employee=self.alice, version=policy.current_version,
                                       read_at=datetime.datetime.now(datetime.UTC), signed_at=datetime.datetime.now(datetime.UTC))
        PolicyVersion.objects.create(policy=policy, version="2.0", body="Be very nice.")
        self.assertEqual(status_for(self.alice, policy.current_version), "outstanding")

    def test_audience_by_entity(self):
        policy = self._publish(title="Dutch rules", entities=[self.nl])
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("policies:read", args=[policy.pk])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("policies:mine")), "Dutch rules")

    def test_reminders_are_rate_limited(self):
        self._publish()
        mail.outbox.clear()
        first = send_all_reminders()
        self.assertEqual(first, 3)  # Hanna, Alice and Bob have not signed
        self.assertEqual(send_all_reminders(), 0)

    def test_status_page(self):
        policy = self._publish()
        self.client.force_login(self.hr.user)
        response = self.client.get(reverse("policies:status", args=[policy.pk]))
        self.assertContains(response, "Alice")
        self.assertNotContains(response, "Bob")  # other entity
        self.assertEqual(self.client.get(reverse("policies:manage")).status_code, 200)
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.get(reverse("policies:manage")).status_code, 403)
