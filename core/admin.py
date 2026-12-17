"""
System settings at /system/, for the admin role (Django superuser).

Only configuration and directory data is registered here. Personal details,
documents, sickness records and leave requests are deliberately NOT registered,
so the technical admin cannot see them: they are only reachable through the
portal screens, which check the HR role and write the audit log.
"""

from django.contrib import admin

from .models import AuditEvent, Employee, Entity


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ["name", "country", "hr_email", "statutory_leave_weeks"]
    fieldsets = [
        (None, {"fields": ["name", "country", "hr_email"]}),
        ("Leave", {"fields": ["statutory_leave_weeks"]}),
        ("Sickness", {"fields": ["fit_note_after_days", "occupational_health_email"]}),
        (
            "Retention (years after employment ends)",
            {
                "fields": [
                    "retention_personnel_file_years",
                    "retention_sickness_years",
                    "retention_payroll_documents_years",
                    "retention_policy_signatures_years",
                ]
            },
        ),
    ]


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    """Directory data and role assignment only. Use this to give the first HR person their role."""

    list_display = ["full_name", "email", "entity", "manager", "end_date"]
    list_filter = ["entity"]
    search_fields = ["first_name", "last_name", "email"]
    fields = ["first_name", "last_name", "email", "entity", "manager", "start_date", "end_date", "hr_for_entities"]
    filter_horizontal = ["hr_for_entities"]


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ["timestamp", "actor_name", "action", "object_type", "object_id", "subject_name", "description"]
    list_filter = ["action", "object_type"]
    search_fields = ["actor_name", "subject_name", "description"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
