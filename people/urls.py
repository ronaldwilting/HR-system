from django.urls import path

from . import views

app_name = "people"

urlpatterns = [
    path("", views.employee_list, name="list"),
    path("me/", views.my_file, name="my_file"),
    path("me/request-change/", views.request_change, name="request_change"),
    path("me/export/", views.export_my_data, name="export"),
    path("add/", views.employee_create, name="create"),
    path("change-requests/", views.change_request_list, name="change_requests"),
    path("change-requests/<int:pk>/decide/", views.change_request_decide, name="change_request_decide"),
    path("<int:pk>/", views.employee_detail, name="detail"),
    path("<int:pk>/edit/", views.employee_edit, name="edit"),
    path("<int:pk>/personal-details/", views.personal_details_edit, name="personal_details"),
    path("<int:pk>/contacts/add/", views.contact_add, name="contact_add"),
    path("contacts/<int:pk>/delete/", views.contact_delete, name="contact_delete"),
    path("<int:pk>/job-history/add/", views.job_change_add, name="job_change_add"),
    path("<int:pk>/documents/upload/", views.document_upload, name="document_upload"),
    path("documents/<int:pk>/download/", views.document_download, name="document_download"),
    path("documents/<int:pk>/delete/", views.document_delete, name="document_delete"),
]
