import logging

import os

from django.contrib import messages
from django.http import JsonResponse
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View

from apps.accounts.permissions import TeacherRequiredMixin
from apps.attendance.models import (
    SessionNote,
    SessionAttendance,
    AttendanceStatus,
)
from apps.meetings.models import TeacherRoom
from apps.meetings.services.livekit_service import (
    create_session_room,
    end_session_room,
    LiveKitConfigurationError,
    LiveKitServiceError,
)
from apps.meetings.views.participant_views import get_session_access_window
from apps.scheduling.models import (
    ClassSession,
    ClassSessionStatus,
)
from apps.teachers.models import Teacher

logger = logging.getLogger(__name__)


class TeacherSessionActionView(TeacherRequiredMixin, View):

    http_method_names = ["post"]

    def get_session(self, request, pk):
        teacher = get_object_or_404(
            Teacher,
            user=request.user,
            is_active=True,
        )

        return get_object_or_404(
            ClassSession.objects.select_related(
                "timetable_slot__timetable__academic_mapping"
            ),
            pk=pk,
            timetable_slot__timetable__academic_mapping__teacher=teacher,
        )


class StartClassView(TeacherSessionActionView):

    def post(self, request, pk):
        session = self.get_session(request, pk)

        if session.status != ClassSessionStatus.SCHEDULED:
            messages.error(
                request,
                "Only scheduled classes can be started.",
            )
            return redirect("accounts:teacher_timetable")

        now, access_start, access_end = get_session_access_window(session)

        if now < access_start:
            messages.error(
                request,
                f"You can start this class from "
                f"{access_start.strftime('%d %B %Y, %I:%M %p')}.",
            )
            return redirect("accounts:teacher_timetable")

        if now > access_end:
            messages.error(
                request,
                "The allowed classroom start window has ended for this session.",
            )
            return redirect("accounts:teacher_timetable")

        mapping = session.timetable_slot.timetable.academic_mapping

        # Ensure the teacher has an active LiveKit room.
        teacher_room_exists = TeacherRoom.objects.filter(
            teacher=mapping.teacher,
            is_active=True,
        ).exists()

        if not teacher_room_exists:
            messages.error(
                request,
                "Your LiveKit classroom has not been configured. "
                "Please contact the administrator.",
            )
            return redirect("accounts:teacher_timetable")

        # Allocate the session-specific LiveKit room at the moment the
        # teacher starts. The permanent TeacherRoom remains the teacher's
        # room configuration; sessions never share an active meeting room.
        try:
            create_session_room(session, mapping.teacher, request.user)
        except (LiveKitConfigurationError, LiveKitServiceError) as exc:
            messages.error(request, str(exc))
            return redirect("accounts:teacher_timetable")

        # Mark the class as started.
        session.status = ClassSessionStatus.STARTED
        session.started_at = timezone.now()

        session.save(
            update_fields=[
                "status",
                "started_at",
                "updated_at",
            ]
        )

        messages.success(
            request,
            "Class started successfully.",
        )

        # Open the LMS LiveKit classroom instead of the old meeting link.
        return redirect(
            "meetings:teacher_classroom",
            session_id=session.pk,
        )


class CompleteClassView(TeacherSessionActionView):
    """Complete a live class only when its attendance is confirmed."""

    def post(self, request, pk):
        from django.db import transaction

        with transaction.atomic():
            # Lock the session row so duplicate submissions cannot complete
            # the same class twice under concurrent requests.
            session = get_object_or_404(
                ClassSession.objects.select_for_update().select_related(
                    "timetable_slot__timetable__academic_mapping"
                ),
                pk=pk,
                timetable_slot__timetable__academic_mapping__teacher__user=request.user,
            )

            if session.status != ClassSessionStatus.STARTED:
                return JsonResponse(
                    {"success": False, "message": "This class is not active."},
                    status=409,
                )

            status = request.POST.get("status")
            if status not in AttendanceStatus.values:
                return JsonResponse(
                    {"success": False, "message": "Select Present or Absent."},
                    status=400,
                )

            if SessionAttendance.objects.filter(session=session).exists():
                return JsonResponse(
                    {"success": False, "message": "Attendance has already been confirmed."},
                    status=409,
                )

            completed_at = timezone.now()
            room_name = session.livekit_room_name
            # A student who remains connected is closed at the same
            # authoritative completion timestamp.
            from apps.meetings.models import SessionParticipantLog
            open_logs = SessionParticipantLog.objects.filter(
                session=session,
                left_at__isnull=True,
            )
            for log in open_logs.iterator():
                log.close(completed_at)

            SessionAttendance.objects.create(
                session=session,
                status=status,
                marked_by=request.user,
                notes=request.POST.get("notes", "").strip(),
            )
            session.status = ClassSessionStatus.COMPLETED
            session.completed_at = completed_at
            session.save(update_fields=["status", "completed_at", "updated_at"])

        # Delete the LiveKit room after the database transaction commits.
        # LiveKit disconnects every remaining participant; student clients
        # also poll Django's session status as a reliable fallback.
        if room_name:
            try:
                end_session_room(room_name)
            except Exception:
                logger.exception(
                    "Class %s completed, but its LiveKit room could not be deleted.",
                    session.pk,
                )

        return JsonResponse({"success": True, "redirect_url": reverse("accounts:teacher_dashboard")})


class MarkAttendanceView(TeacherSessionActionView):
    """Legacy dashboard attendance endpoint intentionally disabled."""
    def post(self, request, pk):
        return JsonResponse({"success": False, "message": "Attendance is now confirmed from the classroom when the teacher ends the session."}, status=410)


class UploadSessionNoteView(TeacherRequiredMixin, View):

    http_method_names = ["post"]

    ALLOWED_EXTENSIONS = {
        ".pdf",
        ".doc",
        ".docx",
        ".ppt",
        ".pptx",
        ".xls",
        ".xlsx",
        ".txt",
        ".jpg",
        ".jpeg",
        ".png",
    }

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

    def post(self, request, pk):
        teacher = get_object_or_404(
            Teacher,
            user=request.user,
            is_active=True,
        )

        session = get_object_or_404(
            ClassSession,
            pk=pk,
            timetable_slot__timetable__academic_mapping__teacher=teacher,
        )

        student_id = (
            session.timetable_slot.timetable.academic_mapping.student_id
        )

        description = request.POST.get(
            "description",
            "",
        ).strip()

        uploaded_file = request.FILES.get("file")

        if not description:
            messages.error(
                request,
                "Please enter a document description.",
            )
            return redirect(
                "accounts:teacher_student_detail",
                pk=student_id,
            )

        if not uploaded_file:
            messages.error(
                request,
                "Please select a file.",
            )
            return redirect(
                "accounts:teacher_student_detail",
                pk=student_id,
            )

        extension = os.path.splitext(uploaded_file.name)[1].lower()

        if extension not in self.ALLOWED_EXTENSIONS:
            messages.error(
                request,
                "Unsupported file format.",
            )
            return redirect(
                "accounts:teacher_student_detail",
                pk=student_id,
            )

        if uploaded_file.size > self.MAX_FILE_SIZE:
            messages.error(
                request,
                "File size cannot exceed 10 MB.",
            )
            return redirect(
                "accounts:teacher_student_detail",
                pk=student_id,
            )

        SessionNote.objects.create(
            session=session,
            uploaded_by=request.user,
            description=description,
            file=uploaded_file,
        )

        messages.success(
            request,
            "Session notes uploaded successfully.",
        )

        return redirect(
            "accounts:teacher_student_detail",
            pk=student_id,
        )
