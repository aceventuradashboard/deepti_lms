
from django.urls import path

from apps.students.views.admin_views import (
    StudentListView,
    StudentCreateView,
    StudentUpdateView,
    StudentToggleActiveView,
    SubjectTeachersAPIView,
    StudentDetailView,
)

app_name = "students"

urlpatterns = [
    # Student listing
    path(
        "admin-portal/students/",
        StudentListView.as_view(),
        name="student_list",
    ),

    # Add student
    path(
        "admin-portal/students/add/",
        StudentCreateView.as_view(),
        name="student_create",
    ),

    # Edit student
    path(
        "admin-portal/students/<int:pk>/edit/",
        StudentUpdateView.as_view(),
        name="student_update",
    ),

    # Activate / Deactivate student
    path(
        "admin-portal/students/<int:pk>/toggle-active/",
        StudentToggleActiveView.as_view(),
        name="student_toggle_active",
    ),

    # API endpoint to fetch teachers for a subject
    path(
        "admin-portal/ajax/subject-teachers/",
        SubjectTeachersAPIView.as_view(),
        name="subject_teachers",
    ),

    # Student detail view
    path(
        "admin-portal/students/<int:pk>/",
        StudentDetailView.as_view(),
        name="student_detail",
    ),
]

