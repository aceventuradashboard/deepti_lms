
from django.urls import path

from apps.teachers.views.admin_views import (
    TeacherListView,
    TeacherCreateView,
    TeacherUpdateView,
    TeacherToggleActiveView,
    TeacherDetailView,
)

app_name = "teachers"

urlpatterns = [

    path(
        "admin-portal/teachers/",
        TeacherListView.as_view(),
        name="teacher_list"
    ),

    path(
        "admin-portal/teachers/add/",
        TeacherCreateView.as_view(),
        name="teacher_create"
    ),

    path(
        "admin-portal/teachers/<int:pk>/edit/",
        TeacherUpdateView.as_view(),
        name="teacher_update"
    ),

    path(
        "admin-portal/teachers/<int:pk>/toggle-active/",
        TeacherToggleActiveView.as_view(),
        name="teacher_toggle_active"
    ),
    path(
        "admin-portal/teachers/<int:pk>/",
        TeacherDetailView.as_view(),
        name="teacher_detail"
    ),

]
