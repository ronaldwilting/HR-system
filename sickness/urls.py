from django.urls import path

from . import views

app_name = "sickness"

urlpatterns = [
    path("", views.my_sickness, name="mine"),
    path("overview/", views.overview, name="overview"),
    path("report/<int:pk>/", views.report_for, name="report_for"),
    path("<int:pk>/", views.absence_detail, name="detail"),
    path("<int:pk>/edit/", views.absence_edit, name="edit"),
    path("<int:pk>/recovered/", views.report_recovered, name="recovered"),
]
