from django import forms

from core.models import Employee, Entity

from .models import Document, EmergencyContact, JobChange, PersonalDetails

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            "first_name",
            "last_name",
            "email",
            "job_title",
            "entity",
            "manager",
            "start_date",
            "end_date",
            "contract_hours_per_week",
            "extra_leave_hours_per_year",
            "hr_for_entities",
        ]
        widgets = {
            "start_date": DATE_INPUT,
            "end_date": DATE_INPUT,
            "hr_for_entities": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, hr_entity_ids=(), **kwargs):
        super().__init__(*args, **kwargs)
        allowed = Entity.objects.filter(id__in=hr_entity_ids)
        self.fields["entity"].queryset = allowed
        self.fields["hr_for_entities"].queryset = allowed
        self.fields["hr_for_entities"].label = "HR role for"
        managers = Employee.objects.current()
        if self.instance.pk:
            managers = managers.exclude(pk=self.instance.pk)
        self.fields["manager"].queryset = managers

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date cannot be before the start date.")
        return cleaned


class PersonalDetailsForm(forms.ModelForm):
    class Meta:
        model = PersonalDetails
        fields = PersonalDetails.EDITABLE_FIELDS
        widgets = {"date_of_birth": DATE_INPUT}


class EmergencyContactForm(forms.ModelForm):
    class Meta:
        model = EmergencyContact
        fields = ["name", "relationship", "phone"]


class JobChangeForm(forms.ModelForm):
    class Meta:
        model = JobChange
        fields = ["effective_date", "job_title", "contract_hours_per_week", "note"]
        widgets = {"effective_date": DATE_INPUT}


ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png", ".xlsx", ".txt"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def validate_upload(uploaded):
    import os

    extension = os.path.splitext(uploaded.name)[1].lower()
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise forms.ValidationError(
            "This file type is not allowed. Use one of: " + ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        )
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise forms.ValidationError("The file is larger than 15 MB.")
    return uploaded


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["title", "document_type", "file", "visible_to_employee", "retain_until"]
        widgets = {"retain_until": DATE_INPUT}

    def clean_file(self):
        return validate_upload(self.cleaned_data["file"])


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject")])
    comment = forms.CharField(max_length=300, required=False)
