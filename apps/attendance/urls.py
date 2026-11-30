from django.urls import path

from apps.attendance.views.teacher_views import (
    StartClassView,
    CompleteClassView,
    MarkAttendanceView,
    UploadSessionNoteView,
)
app_name = "attendance"

urlpatterns = [
    path(
        "teacher/session/<int:pk>/start/",
        StartClassView.as_view(),
        name="start_class",
    ),
    path(
        "teacher/session/<int:pk>/complete/",
        CompleteClassView.as_view(),
        name="complete_class",
    ),
    path(
        "teacher/session/<int:pk>/attendance/",
        MarkAttendanceView.as_view(),
        name="mark_attendance",
    ),
    path(
        "teacher/session/<int:pk>/upload-note/",
        UploadSessionNoteView.as_view(),
        name="upload_session_note",
    ),
]