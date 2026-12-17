from decimal import Decimal

from django import forms

from .models import LeaveBalance, LeaveRequest, LeaveType
from .services import default_hours, overlapping_requests, working_days

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class LeaveRequestForm(forms.ModelForm):
    hours = forms.DecimalField(
        max_digits=6,
        decimal_places=2,
        required=False,
        min_value=Decimal("0.25"),
        help_text="Leave empty to use your contract hours for every working day in the period.",
    )

    class Meta:
        model = LeaveRequest
        fields = ["leave_type", "start_date", "end_date", "hours", "comment"]
        widgets = {"start_date": DATE_INPUT, "end_date": DATE_INPUT}

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.employee = employee
        self.fields["leave_type"].queryset = LeaveType.objects.filter(entity=employee.entity, is_active=True)

    def clean(self):
        cleaned = super().clean()
        start, end, leave_type = cleaned.get("start_date"), cleaned.get("end_date"), cleaned.get("leave_type")
        if not (start and end and leave_type):
            return cleaned
        if end < start:
            raise forms.ValidationError("The end date cannot be before the start date.")
        if start.year != end.year:
            raise forms.ValidationError("Please split leave that crosses the new year into two requests.")
        if working_days(self.employee.entity, start, end) == 0:
            raise forms.ValidationError("This period has no working days.")
        if overlapping_requests(self.employee, start, end).exists():
            raise forms.ValidationError("You already have leave requested or approved in this period.")
        hours = cleaned.get("hours") or default_hours(self.employee, start, end)
        cleaned["hours"] = hours
        if leave_type.deducts_from_balance:
            balance = LeaveBalance.objects.filter(employee=self.employee, leave_type=leave_type, year=start.year).first()
            if balance is None:
                raise forms.ValidationError(
                    f"You have no {leave_type.name.lower()} balance for {start.year} yet. Please contact HR."
                )
            if hours > balance.available_hours:
                raise forms.ValidationError(
                    f"Not enough balance: you asked for {hours} hours and have {balance.available_hours} available."
                )
        return cleaned


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject")])
    comment = forms.CharField(max_length=300, required=False)


class BalanceAdjustmentForm(forms.ModelForm):
    class Meta:
        model = LeaveBalance
        fields = ["entitlement_hours", "carried_over_hours", "carried_over_expires_on", "adjustment_hours", "adjustment_note"]
        widgets = {"carried_over_expires_on": DATE_INPUT}
