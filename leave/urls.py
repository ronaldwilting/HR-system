from django.urls import path

from . import views

app_name = "leave"

urlpatterns = [
    path("", views.my_leave, name="my_leave"),
    path("request/", views.request_leave, name="request"),
    path("request/hours/", views.hours_preview, name="hours_preview"),
    path("<int:pk>/cancel/", views.cancel_leave, name="cancel"),
    path("approvals/", views.approvals, name="approvals"),
    path("<int:pk>/decide/", views.decide, name="decide"),
    path("calendar/", views.team_calendar, name="calendar"),
    path("employee/<int:pk>/", views.employee_leave, name="employee"),
    path("employee/<int:pk>/create-balances/", views.create_employee_balances, name="create_balances"),
    path("balance/<int:pk>/adjust/", views.adjust_balance, name="adjust_balance"),
    path("payroll-export/", views.payroll_export, name="payroll_export"),
]
