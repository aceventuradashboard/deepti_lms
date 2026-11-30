
"""Root URL configuration for the LMS project."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),

    # Accounts and role-based dashboards
    path("", include("apps.accounts.urls")),

    # Module URL includes
    path("", include("apps.students.urls")),
    path("", include("apps.subjects.urls")),
    path("", include("apps.teachers.urls")),

    path("enrollments/", include("apps.enrollments.urls")),
    path("scheduling/", include("apps.scheduling.urls")),
    path("meetings/", include("apps.meetings.urls")),
    path("sessions/", include("apps.sessions.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("billing/", include("apps.billing.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("audit/", include("apps.audit.urls")),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )
