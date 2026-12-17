from django.urls import path

from . import views

app_name = "policies"

urlpatterns = [
    path("", views.my_policies, name="mine"),
    path("<int:pk>/", views.read_policy, name="read"),
    path("version/<int:pk>/file/", views.version_file, name="file"),
    path("version/<int:pk>/sign/", views.sign_policy, name="sign"),
    path("manage/", views.manage, name="manage"),
    path("manage/new/", views.create_policy, name="create"),
    path("<int:pk>/new-version/", views.new_version, name="new_version"),
    path("<int:pk>/status/", views.policy_status, name="status"),
    path("<int:pk>/remind/", views.remind, name="remind"),
]
