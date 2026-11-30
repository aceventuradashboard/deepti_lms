
from django.urls import path

from apps.meetings.views.admin_views import CreateTeacherRoomView
from apps.meetings.views.classroom_views import (
    AdminClassroomView,
    TeacherClassroomView,
    ParentClassroomView,
)
from apps.meetings.views.participant_views import ParticipantTokenView

app_name = "meetings"

urlpatterns = [
    path(
        "teachers/<int:teacher_id>/create-room/",
        CreateTeacherRoomView.as_view(),
        name="create_teacher_room",
    ),

    path(
        "teacher/classroom/<int:session_id>/",
        TeacherClassroomView.as_view(),
        name="teacher_classroom",
    ),

    path(
        "parent/classroom/<int:session_id>/",
        ParentClassroomView.as_view(),
        name="parent_classroom",
    ),

    path(
        "admin/classroom/<int:session_id>/",
        AdminClassroomView.as_view(),
        name="admin_classroom",
    ),

    path(
        "session/<int:session_id>/token/",
        ParticipantTokenView.as_view(),
        name="participant_token",
    ),
]
