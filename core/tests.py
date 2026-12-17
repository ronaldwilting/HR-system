import datetime
from types import SimpleNamespace

from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse

from core import permissions as perms
from core.auth import PortalSocialAccountAdapter
from core.models import AuditEvent, Employee, add_months
from core.retention import apply_retention
from core.testing import make_employee, make_entities
from people.models import PersonalDetails
from sickness.models import Absence


class PermissionTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.hr_nl = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.manager = make_employee(self.nl, "Mark")
        self.alice = make_employee(self.nl, "Alice", manager=self.manager)
        self.bob = make_employee(self.uk, "Bob")

    def test_roles(self):
        self.assertTrue(perms.is_hr(self.hr_nl))
        self.assertTrue(perms.is_manager(self.manager))
        self.assertFalse(perms.is_manager(self.alice))

    def test_manager_sees_basic_but_not_full_file(self):
        self.assertTrue(perms.can_view_basic_details(self.manager, self.alice))
        self.assertFalse(perms.can_view_full_file(self.manager, self.alice))
        self.assertFalse(perms.can_view_sickness_notes(self.manager, self.alice))

    def test_hr_is_scoped_to_entity(self):
        self.assertTrue(perms.can_view_full_file(self.hr_nl, self.alice))
        self.assertFalse(perms.can_view_full_file(self.hr_nl, self.bob))

    def test_colleague_sees_nothing(self):
        self.assertFalse(perms.can_view_basic_details(self.bob, self.alice))

    def test_nobody_decides_own_leave(self):
        self.assertFalse(perms.can_decide_leave(self.hr_nl, self.hr_nl))


class PageAccessTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.hr_nl = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.manager = make_employee(self.nl, "Mark")
        self.alice = make_employee(self.nl, "Alice", manager=self.manager)
        self.bob = make_employee(self.uk, "Bob")

    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_login_page_and_health_are_public(self):
        self.assertEqual(self.client.get(reverse("account_login")).status_code, 200)
        self.assertEqual(self.client.get(reverse("core:health")).status_code, 200)

    def test_every_role_can_open_dashboard(self):
        for person in (self.hr_nl, self.manager, self.alice):
            self.client.force_login(person.user)
            self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200, person)

    def test_user_without_employee_record_is_refused(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_user(username="x@example.com", email="x@example.com")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 403)

    def test_audit_log_access(self):
        self.client.force_login(self.alice.user)
        self.assertEqual(self.client.get(reverse("core:audit_log")).status_code, 403)
        self.client.force_login(self.hr_nl.user)
        self.assertEqual(self.client.get(reverse("core:audit_log")).status_code, 200)

    def test_dev_login_is_off_outside_debug(self):
        self.assertEqual(self.client.get(reverse("core:dev_login")).status_code, 404)


class SignInTests(TestCase):
    def setUp(self):
        self.nl, _ = make_entities()
        self.alice = make_employee(self.nl, "Alice")
        self.leaver = make_employee(self.nl, "Leo", end_date=datetime.date(2020, 6, 30))

    def _sociallogin(self, email):
        return SimpleNamespace(user=SimpleNamespace(email=email), email_addresses=[], is_existing=True)

    def test_only_current_employees_may_sign_in(self):
        adapter = PortalSocialAccountAdapter()
        self.assertTrue(adapter.is_open_for_signup(None, self._sociallogin("ALICE@example.com")))
        self.assertFalse(adapter.is_open_for_signup(None, self._sociallogin("leo@example.com")))
        self.assertFalse(adapter.is_open_for_signup(None, self._sociallogin("stranger@example.com")))


class AuditEventTests(TestCase):
    def test_audit_events_cannot_be_changed_or_deleted(self):
        event = AuditEvent.objects.create(actor_name="x", action=AuditEvent.ACTION_VIEW, object_type="test")
        event.description = "changed"
        with self.assertRaises(PermissionDenied):
            event.save()
        with self.assertRaises(PermissionDenied):
            event.delete()


class DateHelperTests(TestCase):
    def test_add_months_clamps(self):
        self.assertEqual(add_months(datetime.date(2026, 1, 31), 1), datetime.date(2026, 2, 28))
        self.assertEqual(add_months(datetime.date(2027, 1, 1), 6), datetime.date(2027, 7, 1))


class RetentionTests(TestCase):
    def setUp(self):
        self.nl, _ = make_entities()
        self.leaver = make_employee(self.nl, "Leo", end_date=datetime.date(2020, 6, 30))
        PersonalDetails.objects.create(employee=self.leaver, city="Utrecht")
        Absence.objects.create(employee=self.leaver, start_date=datetime.date(2020, 3, 1), end_date=datetime.date(2020, 3, 3))
        self.current = make_employee(self.nl, "Cara")
        Absence.objects.create(employee=self.current, start_date=datetime.date(2020, 3, 1), end_date=datetime.date(2020, 3, 3))

    def test_dry_run_deletes_nothing(self):
        report = apply_retention(apply=False, today=datetime.date(2030, 1, 1))
        self.assertTrue(report.actions)
        self.assertEqual(Absence.objects.count(), 2)

    def test_apply_removes_leaver_data_and_anonymises(self):
        apply_retention(apply=True, today=datetime.date(2030, 1, 1))
        self.assertFalse(Absence.objects.filter(employee=self.leaver).exists())
        self.assertFalse(PersonalDetails.objects.filter(employee=self.leaver).exists())
        self.assertTrue(Absence.objects.filter(employee=self.current).exists())
        leaver = Employee.objects.get(pk=self.leaver.pk)
        self.assertIsNotNone(leaver.anonymised_at)
        self.assertNotIn("Leo", leaver.full_name)

    def test_nothing_happens_before_period_ends(self):
        apply_retention(apply=True, today=datetime.date(2021, 1, 1))
        self.assertTrue(Absence.objects.filter(employee=self.leaver).exists())


@override_settings(DEBUG=True, DEV_LOGIN_ENABLED=True)
class DevLoginTests(TestCase):
    def test_dev_login_signs_in(self):
        nl, _ = make_entities()
        alice = make_employee(nl, "Alice")
        response = self.client.post(reverse("core:dev_login"), {"employee": alice.pk})
        self.assertRedirects(response, reverse("core:dashboard"))


class CommandTests(TestCase):
    def test_setup_and_first_hr(self):
        from django.core.management import call_command

        call_command("setup_initial_data", stdout=open("/dev/null", "w"))
        call_command("add_first_hr", "First.HR@example.com", "First", "HR", "Forefront RF BV", stdout=open("/dev/null", "w"))
        employee = Employee.objects.get(email="first.hr@example.com")
        self.assertTrue(perms.is_hr(employee))
        self.assertEqual(employee.hr_for_entities.count(), 2)


@override_settings(
    SOCIALACCOUNT_PROVIDERS={
        "microsoft": {"APPS": [{"client_id": "test-client", "secret": "x", "settings": {"tenant": "test-tenant"}}]}
    }
)
class MicrosoftRedirectTests(TestCase):
    def test_sign_in_button_goes_to_own_tenant(self):
        response = self.client.post("/accounts/microsoft/login/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://login.microsoftonline.com/test-tenant/oauth2/v2.0/authorize"))
