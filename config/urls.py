from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Employee portal: system settings"
admin.site.site_title = "Employee portal admin"

# Uploaded files are never served directly, not even in development:
# they go through download views that check permissions and write the audit log.
urlpatterns = [
    path("", include("core.urls")),
    path("people/", include("people.urls")),
    path("leave/", include("leave.urls")),
    path("sickness/", include("sickness.urls")),
    path("policies/", include("policies.urls")),
    path("accounts/", include("allauth.urls")),
    path("system/", admin.site.urls),
]
