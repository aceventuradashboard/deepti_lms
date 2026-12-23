
from django.urls import path

from apps.meetings.views.admin_views import CreateTeacherRoomView
from apps.meetings.views.classroom_views import (
    AdminClassroomView,
    TeacherClassroomView,
    ParentClassroomView,
)
from apps.meetings.views.participant_views import (
    ParticipantTokenView,
    ParticipantPresenceView,
    SessionParticipantSummaryView,
    ClassroomSessionStatusView,
)
from apps.meetings.views.webhook_views import LiveKitWebhookView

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
    path(
        "webhooks/livekit/",
        LiveKitWebhookView.as_view(),
        name="livekit_webhook",
    ),
    path(
        "session/<int:session_id>/presence/",
        ParticipantPresenceView.as_view(),
        name="participant_presence",
    ),
    path(
        "session/<int:session_id>/participant-summary/",
        SessionParticipantSummaryView.as_view(),
        name="participant_summary",
    ),
    path(
        "session/<int:session_id>/status/",
        ClassroomSessionStatusView.as_view(),
        name="classroom_session_status",
    ),
]
