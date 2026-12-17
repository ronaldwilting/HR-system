import datetime
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from core.testing import make_employee, make_entities

from .models import LeaveBalance, LeaveRequest, LeaveType, PublicHoliday
from .services import carry_over, create_balances, default_hours, working_days


class LeaveCalculationTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.alice = make_employee(self.nl, "Alice", contract_hours_per_week=Decimal("32"))
        PublicHoliday.objects.create(country="NL", date=datetime.date(2027, 4, 27), name="King's Day")

    def test_working_days_skip_weekends_and_holidays(self):
        # Mon 26 April to Sun 2 May 2027: five weekdays, one of them King's Day.
        self.assertEqual(working_days(self.nl, datetime.date(2027, 4, 26), datetime.date(2027, 5, 2)), 4)
        # The UK entity does not get the Dutch holiday.
        self.assertEqual(working_days(self.uk, datetime.date(2027, 4, 26), datetime.date(2027, 5, 2)), 5)

    def test_default_hours_use_contract_hours(self):
        self.assertEqual(default_hours(self.alice, datetime.date(2027, 4, 26), datetime.date(2027, 4, 26)), Decimal("6.40"))

    def test_statutory_entitlement_and_pro_rata(self):
        create_balances(2027)
        balance = LeaveBalance.objects.get(employee=self.alice, year=2027)
        self.assertEqual(balance.entitlement_hours, Decimal("128.00"))  # 4 × 32
        starter = make_employee(self.nl, "Sam", start_date=datetime.date(2027, 7, 2))
        create_balances(2027)
        self.assertEqual(LeaveBalance.objects.get(employee=starter, year=2027).entitlement_hours, Decimal("80.22"))  # 183/365 of 4 × 40

    def test_balances_are_not_duplicated(self):
        self.assertEqual(create_balances(2027), 1)
        self.assertEqual(create_balances(2027), 0)

    def test_carry_over_with_cap_and_expiry(self):
        bob = make_employee(self.uk, "Bob")
        create_balances(2026)
        carry_over(2026)
        nl_balance = LeaveBalance.objects.get(employee=self.alice, year=2027)
        self.assertEqual(nl_balance.carried_over_hours, Decimal("128.00"))
        self.assertEqual(nl_balance.carried_over_expires_on, datetime.date(2027, 6, 30))
        uk_balance = LeaveBalance.objects.get(employee=bob, year=2027)
        self.assertEqual(uk_balance.carried_over_hours, Decimal("40"))  # capped
        self.assertEqual(uk_balance.carried_over_expires_on, datetime.date(2027, 3, 31))

    def test_expired_carry_over_only_counts_what_was_used(self):
        balance = LeaveBalance.objects.create(
            employee=self.alice,
            leave_type=LeaveType.objects.get(entity=self.nl, name="Statutory leave"),
            year=2027,
            entitlement_hours=Decimal("100"),
            carried_over_hours=Decimal("20"),
            carried_over_expires_on=datetime.date(2027, 6, 30),
        )
        LeaveRequest.objects.create(
            employee=self.alice,
            leave_type=balance.leave_type,
            start_date=datetime.date(2027, 3, 1),
            end_date=datetime.date(2027, 3, 2),
            hours=Decimal("12"),
            status=LeaveRequest.STATUS_APPROVED,
        )
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2027, 8, 1)):
            self.assertEqual(balance.usable_carried_over_hours, Decimal("12"))
            self.assertEqual(balance.remaining_hours, Decimal("100"))
        with mock.patch("django.utils.timezone.localdate", return_value=datetime.date(2027, 5, 1)):
            self.assertEqual(balance.remaining_hours, Decimal("108"))


class LeaveFlowTests(TestCase):
    def setUp(self):
        self.nl, self.uk = make_entities()
        self.hr = make_employee(self.nl, "Hanna", hr_for=[self.nl])
        self.manager = make_employee(self.nl, "Mark")
        self.alice = make_employee(self.nl, "Alice", manager=self.manager)
        self.bob = make_employee(self.uk, "Bob")
        create_balances(2027)
        self.statutory = LeaveType.objects.get(entity=self.nl, name="Statutory leave")

    def _request(self, **overrides):
        data = {"leave_type": self.statutory.pk, "start_date": "2027-05-10", "end_date": "2027-05-14", "hours": "", "comment": ""}
        data.update(overrides)
        return self.client.post(reverse("leave:request"), data)

    def test_request_approve_and_notify(self):
        self.client.force_login(self.alice.user)
        response = self._request()
        self.assertRedirects(response, reverse("leave:my_leave"), fetch_redirect_response=False)
        leave = LeaveRequest.objects.get(employee=self.alice)
        self.assertEqual(leave.hours, Decimal("40.00"))
        self.assertIn("mark@example.com", mail.outbox[-1].to)

        self.client.force_login(self.manager.user)
        response = self.client.post(reverse("leave:decide", args=[leave.pk]), {"decision": "approve"}, HTTP_HX_REQUEST="true")
        self.assertContains(response, "Approved")
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveRequest.STATUS_APPROVED)
        self.assertIn("alice@example.com", mail.outbox[-1].to)
        self.assertEqual(LeaveBalance.objects.get(employee=self.alice, year=2027).taken_hours, Decimal("40.00"))

    def test_cannot_exceed_balance(self):
        self.client.force_login(self.alice.user)
        response = self._request(hours="500")
        self.assertContains(response, "Not enough balance")

    def test_overlap_is_refused(self):
        self.client.force_login(self.alice.user)
        self._request()
        response = self._request(start_date="2027-05-12", end_date="2027-05-12")
        self.assertContains(response, "already have leave")

    def test_unrelated_person_cannot_decide(self):
        self.client.force_login(self.alice.user)
        self._request()
        leave = LeaveRequest.objects.get()
        self.client.force_login(self.bob.user)
        self.assertEqual(self.client.post(reverse("leave:decide", args=[leave.pk]), {"decision": "approve"}).status_code, 403)

    def test_special_leave_needs_no_balance(self):
        special = LeaveType.objects.get(entity=self.nl, name="Special leave")
        self.client.force_login(self.alice.user)
        response = self._request(leave_type=special.pk)
        self.assertEqual(response.status_code, 302)

    def test_pages_render(self):
        self.client.force_login(self.alice.user)
        self._request()
        for name in ["leave:my_leave", "leave:request"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertContains(
            self.client.get(reverse("leave:hours_preview"), {"start_date": "2027-05-10", "end_date": "2027-05-14"}),
            "5 working days",
        )
        self.client.force_login(self.manager.user)
        self.assertContains(self.client.get(reverse("leave:approvals")), "Alice")
        self.assertContains(self.client.get(reverse("leave:calendar"), {"month": "2027-05"}), "Alice")
        self.client.force_login(self.hr.user)
        response = self.client.get(reverse("leave:payroll_export"), {"month": "2027-05"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(reverse("leave:employee", args=[self.alice.pk])).status_code, 200)
