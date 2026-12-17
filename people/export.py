"""Collects all data held about one employee, for a GDPR access request."""

from django.forms.models import model_to_dict


def _rows(queryset, exclude=()):
    return [model_to_dict(obj, exclude=list(exclude)) for obj in queryset]


def employee_data(employee):
    from leave.models import LeaveBalance, LeaveRequest
    from policies.models import Acknowledgement
    from sickness.models import Absence

    from .models import ChangeRequest, PersonalDetails

    details = PersonalDetails.objects.filter(employee=employee).first()
    return {
        "employee": {
            **model_to_dict(employee, exclude=["user", "hr_for_entities"]),
            "entity": employee.entity.name,
            "manager": employee.manager.full_name if employee.manager else None,
        },
        "personal_details": model_to_dict(details, exclude=["id", "employee"]) if details else None,
        "emergency_contacts": _rows(employee.emergency_contacts.all(), exclude=["employee"]),
        "job_history": _rows(employee.job_history.all(), exclude=["employee", "recorded_by"]),
        "documents": [
            {"title": d.title, "type": d.get_document_type_display(), "uploaded_at": d.uploaded_at}
            for d in employee.documents.filter(visible_to_employee=True)
        ],
        "change_requests": _rows(ChangeRequest.objects.filter(employee=employee), exclude=["employee", "decided_by"]),
        "leave_balances": [
            {
                "year": b.year,
                "type": b.leave_type.name,
                "entitlement_hours": b.entitlement_hours,
                "carried_over_hours": b.carried_over_hours,
                "taken_hours": b.taken_hours,
                "remaining_hours": b.remaining_hours,
            }
            for b in LeaveBalance.objects.filter(employee=employee).select_related("leave_type")
        ],
        "leave_requests": _rows(LeaveRequest.objects.filter(employee=employee), exclude=["employee", "decided_by"]),
        "absences": _rows(Absence.objects.filter(employee=employee), exclude=["employee", "reported_by"]),
        "policy_acknowledgements": [
            {
                "policy": a.version.policy.title,
                "version": a.version.version,
                "read_at": a.read_at,
                "signed_at": a.signed_at,
            }
            for a in Acknowledgement.objects.filter(employee=employee).select_related("version__policy")
        ],
    }
