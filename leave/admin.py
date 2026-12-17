from django.contrib import admin

from .models import LeaveType, PublicHoliday


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ["name", "entity", "entitlement", "deducts_from_balance", "carry_over_max_hours", "carry_over_expiry_months", "is_active"]
    list_filter = ["entity"]


@admin.register(PublicHoliday)
class PublicHolidayAdmin(admin.ModelAdmin):
    list_display = ["date", "name", "country"]
    list_filter = ["country"]
    date_hierarchy = "date"
