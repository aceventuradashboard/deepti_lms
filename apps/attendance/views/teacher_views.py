
import os
from datetime import datetime, timedelta

from django.contrib import messages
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
from apps.scheduling.models import (
    ClassSession,
    ClassSessionStatus,
)
from apps.teachers.models import Teacher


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

        now = timezone.localtime()
        today = now.date()

        scheduled_date = session.scheduled_date
        scheduled_start_time = session.start_time

        if scheduled_date != today:
            messages.error(
                request,
                f"This class is scheduled for "
                f"{scheduled_date.strftime('%d %B %Y')}. "
                f"You can start it only on the scheduled date.",
            )
            return redirect("accounts:teacher_timetable")

        scheduled_datetime = timezone.make_aware(
            datetime.combine(
                scheduled_date,
                scheduled_start_time,
            ),
            timezone.get_current_timezone(),
        )

        allowed_start_time = scheduled_datetime - timedelta(minutes=30)

        if now < allowed_start_time:
            messages.error(
                request,
                f"You can start this class only 30 minutes before "
                f"its scheduled start time. Please try again at "
                f"{allowed_start_time.strftime('%I:%M %p')}.",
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

    def post(self, request, pk):
        session = self.get_session(request, pk)

        if session.status != ClassSessionStatus.STARTED:
            messages.error(
                request,
                "Start the class before completing it.",
            )
            return redirect("accounts:teacher_dashboard")

        session.status = ClassSessionStatus.COMPLETED
        session.completed_at = timezone.now()

        session.save(
            update_fields=[
                "status",
                "completed_at",
                "updated_at",
            ]
        )

        messages.success(
            request,
            "Class marked as completed. Please record attendance.",
        )

        return redirect("accounts:teacher_dashboard")


class MarkAttendanceView(TeacherSessionActionView):

    def post(self, request, pk):
        session = self.get_session(request, pk)

        if session.status != ClassSessionStatus.COMPLETED:
            messages.error(
                request,
                "Attendance can only be recorded after completing the class.",
            )
            return redirect("accounts:teacher_dashboard")

        status = request.POST.get("status")

        if status not in AttendanceStatus.values:
            messages.error(
                request,
                "Select a valid attendance status.",
            )
            return redirect("accounts:teacher_dashboard")

        attendance, created = SessionAttendance.objects.get_or_create(
            session=session,
            defaults={
                "status": status,
                "marked_by": request.user,
                "notes": request.POST.get("notes", "").strip(),
            },
        )

        if not created:
            attendance.status = status
            attendance.marked_by = request.user
            attendance.notes = request.POST.get("notes", "").strip()

            try:
                attendance.full_clean()
                attendance.save()
            except ValidationError:
                messages.error(
                    request,
                    "Unable to update attendance.",
                )
                return redirect("accounts:teacher_dashboard")

        messages.success(
            request,
            "Attendance recorded successfully.",
        )

        return redirect("accounts:teacher_dashboard")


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
