
from django.urls import path

from apps.subjects.views.admin_views import (
    SubjectListView,
    SubjectCreateView,
    SubjectUpdateView,
    SubjectToggleActiveView,
)

app_name = "subjects"

urlpatterns = [

    path(
        "admin-portal/subjects/",
        SubjectListView.as_view(),
        name="subject_list"
    ),

    path(
        "admin-portal/subjects/add/",
        SubjectCreateView.as_view(),
        name="subject_create"
    ),

    path(
        "admin-portal/subjects/<int:pk>/edit/",
        SubjectUpdateView.as_view(),
        name="subject_update"
    ),

    path(
        "admin-portal/subjects/<int:pk>/toggle-active/",
        SubjectToggleActiveView.as_view(),
        name="subject_toggle_active"
    ),

]
