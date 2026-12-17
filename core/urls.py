from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("health/", views.health, name="health"),
    path("audit-log/", views.audit_log, name="audit_log"),
    path("dev-login/", views.dev_login, name="dev_login"),
]
