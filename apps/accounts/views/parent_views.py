
import json
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounts.permissions import ParentRequiredMixin
from apps.students.models import Student, StudentSubjectTeacher
from apps.scheduling.models import ClassSession, ClassSessionStatus
from apps.attendance.models import AttendanceStatus
from apps.meetings.models import TeacherRoom
from apps.accounts.models import ParentConsent
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib import messages


class ParentBaseView(ParentRequiredMixin, TemplateView):
    """Shared parent access, child selection and session helpers."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and getattr(request.user, "role", "") == "PARENT":
            version = "1.0"
            child_ids = Student.objects.filter(parent=request.user, is_active=True).values_list("id", flat=True)
            for child_id in child_ids:
                current = ParentConsent.objects.filter(
                    parent=request.user, student_id=child_id,
                    privacy_notice_version=version, consent_granted=True,
                    withdrawn_at__isnull=True,
                ).exists()
                if not current:
                    return redirect("accounts:parent_consent", student_id=child_id)
        return super().dispatch(request, *args, **kwargs)

    def get_children(self):
        return Student.objects.filter(
            parent=self.request.user,
            is_active=True,
        ).order_by("first_name", "last_name")

    def get_selected_student(self):
        children = self.get_children()
        selected_id = self.request.GET.get("student")
        if selected_id:
            selected = get_object_or_404(children, pk=selected_id)
            self.request.session["parent_selected_student_id"] = selected.pk
            return selected

        remembered_id = self.request.session.get("parent_selected_student_id")
        if remembered_id:
            selected = children.filter(pk=remembered_id).first()
            if selected:
                return selected

        selected = children.first()
        if selected:
            self.request.session["parent_selected_student_id"] = selected.pk
        return selected

    @staticmethod
    def get_session_queryset():
        return (
            ClassSession.objects.select_related(
                "timetable_slot__timetable",
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__subject",
                "timetable_slot__timetable__academic_mapping__teacher__user",
                "attendance",
                "teacher_remark",
            )
            .prefetch_related("uploaded_notes")
            .order_by("scheduled_date", "start_time")
        )

    @staticmethod
    def add_meeting_access(session):
        """
        Enable parent access to the LMS LiveKit classroom.

        Access is available only when:
        - The teacher has an active LiveKit room.
        - The class has been started by the teacher.
        - The current time is within the permitted session window.

        The old external meeting URL is no longer used.
        """

        session.meeting_available = False
        session.parent_meeting_link = None

        try:
            timetable = session.timetable_slot.timetable
            mapping = timetable.academic_mapping

            # The parent must not join before the teacher starts.
            if session.status != ClassSessionStatus.STARTED:
                return session

            if not mapping.is_active:
                return session

            if not mapping.student.is_active:
                return session

            if not mapping.teacher.is_active:
                return session

            if not mapping.teacher.user.is_active:
                return session

            if not timetable.is_active:
                return session

            if not session.timetable_slot.is_active:
                return session

            # Confirm that the teacher has an active LiveKit room.
            has_livekit_room = TeacherRoom.objects.filter(
                teacher=mapping.teacher,
                is_active=True,
            ).exists()

            if not has_livekit_room:
                return session

            timezone_name = timetable.timezone or "Asia/Kolkata"

            try:
                session_tz = ZoneInfo(timezone_name)
            except (ZoneInfoNotFoundError, ValueError):
                session_tz = timezone.get_current_timezone()

            now_local = timezone.now().astimezone(session_tz)

            start_datetime = datetime.combine(
                session.scheduled_date,
                session.start_time,
                tzinfo=session_tz,
            )

            end_datetime = datetime.combine(
                session.scheduled_date,
                session.end_time,
                tzinfo=session_tz,
            )

            # Handle sessions that finish after midnight.
            if end_datetime <= start_datetime:
                end_datetime += timedelta(days=1)

            access_start = start_datetime - timedelta(minutes=30)
            access_end = end_datetime + timedelta(minutes=30)

            if access_start <= now_local <= access_end:
                session.meeting_available = True

                # This is an internal LMS route, not an external URL.
                session.parent_meeting_link = None

        except (AttributeError, TypeError, ValueError):
            # Incomplete scheduling information keeps access disabled.
            pass

        return session

    @classmethod
    def add_meeting_access_to_sessions(cls, sessions):
        for session in sessions:
            cls.add_meeting_access(session)

        return sessions


class ParentDashboardView(ParentBaseView):
    template_name = "parent_portal/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        children = self.get_children()
        student = self.get_selected_student()
        today = timezone.localdate()

        context.update({
            "active_tab": getattr(self, "active_tab", "overview"),
            "children": children,
            "selected_student": student,
            "today": today,
            "course_cards": [],
            "today_sessions": [],
            "upcoming_sessions": [],
            "recent_sessions": [],
            "has_children": children.exists(),

            "total_assigned_sessions": 0,
            "total_present_sessions": 0,
            "total_absent_sessions": 0,
            "total_pending_attendance": 0,

            "attendance_chart_labels": json.dumps([
                "Present",
                "Absent",
                "Pending",
            ]),
            "attendance_chart_data": json.dumps([0, 0, 0]),
        })

        if not student:
            return context

        mappings = list(
            StudentSubjectTeacher.objects.filter(
                student=student,
                is_active=True,
                subject__is_active=True,
                teacher__is_active=True,
            )
            .select_related(
                "subject",
                "teacher__user",
            )
            .order_by("subject__subject_name")
        )

        all_sessions = self.get_session_queryset().filter(
            timetable_slot__timetable__academic_mapping__student=student,
            timetable_slot__timetable__academic_mapping__is_active=True,
        )

        cancelled_sessions = list(
            all_sessions.filter(
                status=ClassSessionStatus.CANCELLED
            )
            .order_by(
                "-scheduled_date",
                "-start_time",
            )[:10]
        )

        # Cancelled sessions are not included in assigned session totals.
        assigned_sessions = all_sessions.exclude(
            status=ClassSessionStatus.CANCELLED
        )

        total_assigned_sessions = assigned_sessions.count()

        total_present_sessions = assigned_sessions.filter(
            attendance__status=AttendanceStatus.PRESENT
        ).count()

        total_absent_sessions = assigned_sessions.filter(
            attendance__status=AttendanceStatus.ABSENT
        ).count()

        # Pending includes sessions for which attendance has not yet
        # been recorded, including upcoming scheduled sessions.
        total_pending_attendance = max(
            total_assigned_sessions
            - total_present_sessions
            - total_absent_sessions,
            0,
        )

        today_sessions = list(
            all_sessions.filter(
                scheduled_date=today,
            ).order_by("start_time")
        )

        upcoming_sessions = list(
            all_sessions.filter(
                scheduled_date__gt=today,
                status=ClassSessionStatus.SCHEDULED,
            ).order_by("scheduled_date", "start_time")[:6]
        )

        # Show the latest completed sessions first on the dashboard.
        recent_sessions = list(
            all_sessions.filter(
                scheduled_date__lte=today,
                status=ClassSessionStatus.COMPLETED,
            ).order_by(
                "-scheduled_date",
                "-start_time",
            )[:6]
        )

        self.add_meeting_access_to_sessions(today_sessions)
        self.add_meeting_access_to_sessions(upcoming_sessions)
        self.add_meeting_access_to_sessions(recent_sessions)

        course_cards = []

        for mapping in mappings:
            mapping_sessions = all_sessions.filter(
                timetable_slot__timetable__academic_mapping=mapping
            )

            present_count = mapping_sessions.filter(
                attendance__status=AttendanceStatus.PRESENT
            ).count()

            absent_count = mapping_sessions.filter(
                attendance__status=AttendanceStatus.ABSENT
            ).count()

            pending_count = mapping_sessions.exclude(
                status=ClassSessionStatus.CANCELLED
            ).filter(
                attendance__isnull=True,
            ).count()

            resource_count = mapping_sessions.aggregate(
                total=Count("uploaded_notes", distinct=True)
            )["total"] or 0

            next_session = (
                mapping_sessions.filter(
                    scheduled_date__gte=today,
                    status=ClassSessionStatus.SCHEDULED,
                )
                .order_by("scheduled_date", "start_time")
                .first()
            )

            if next_session:
                self.add_meeting_access(next_session)

            course_cards.append({
                "mapping": mapping,
                "present_count": present_count,
                "absent_count": absent_count,
                "pending_count": pending_count,
                "resource_count": resource_count,
                "next_session": next_session,
            })

        context.update({
            "course_cards": course_cards,
            "today_sessions": today_sessions,
            "upcoming_sessions": upcoming_sessions,
            "recent_sessions": recent_sessions,

            "total_assigned_sessions": total_assigned_sessions,
            "total_present_sessions": total_present_sessions,
            "total_absent_sessions": total_absent_sessions,
            "total_pending_attendance": total_pending_attendance,


            # Chart values are generated from actual database counts.
            "attendance_chart_labels": json.dumps([
                "Present",
                "Absent",
                "Pending",
            ]),
            "attendance_chart_data": json.dumps([
                total_present_sessions,
                total_absent_sessions,
                total_pending_attendance,
            ]),
        })

        return context


class ParentCourseDetailView(ParentBaseView):
    template_name = "parent_portal/course_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        student = self.get_selected_student()

        if not student:
            from django.http import Http404
            raise Http404("No student profile is linked to this account.")

        mapping = get_object_or_404(
            StudentSubjectTeacher.objects.select_related(
                "student",
                "subject",
                "teacher__user",
            ),
            pk=self.kwargs["mapping_pk"],
            student=student,
            student__parent=self.request.user,
            is_active=True,
        )

        today = timezone.localdate()

        sessions = self.get_session_queryset().filter(
            timetable_slot__timetable__academic_mapping=mapping
        )

        present_count = sessions.filter(
            attendance__status=AttendanceStatus.PRESENT
        ).count()

        absent_count = sessions.filter(
            attendance__status=AttendanceStatus.ABSENT
        ).count()

        pending_count = sessions.exclude(
            status=ClassSessionStatus.CANCELLED
        ).filter(
            attendance__isnull=True,
        ).count()

        # Oldest session first, followed by newer sessions.
        session_history = list(
            sessions.order_by(
                "scheduled_date",
                "start_time",
            )
        )

        self.add_meeting_access_to_sessions(session_history)

        upcoming_sessions = list(
            sessions.filter(
                scheduled_date__gte=today,
                status=ClassSessionStatus.SCHEDULED,
            ).order_by(
                "scheduled_date",
                "start_time",
            )
        )

        self.add_meeting_access_to_sessions(upcoming_sessions)

        resource_count = sessions.aggregate(
            total=Count("uploaded_notes", distinct=True)
        )["total"] or 0

        total_assigned_sessions = sessions.exclude(
            status=ClassSessionStatus.CANCELLED
        ).count()

        context.update({
            "selected_student": student,
            "mapping": mapping,

            "sessions": session_history,
            "upcoming_sessions": upcoming_sessions,

            "present_count": present_count,
            "absent_count": absent_count,
            "pending_count": pending_count,
            "total_assigned_sessions": total_assigned_sessions,


            "resource_count": resource_count,
        })

        return context


class ParentCoursesView(ParentDashboardView):
    """Parent's enrolled-subject listing, using the same secure data scope."""

    active_tab = "courses"


@login_required
def parent_consent_view(request, student_id):
    if getattr(request.user, "role", "") != "PARENT":
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    student = get_object_or_404(Student, pk=student_id, parent=request.user, is_active=True)
    version = "1.0"
    existing = ParentConsent.objects.filter(parent=request.user, student=student, privacy_notice_version=version, consent_granted=True, withdrawn_at__isnull=True).first()
    if existing:
        next_child = Student.objects.filter(parent=request.user, is_active=True).exclude(
            parent_consents__privacy_notice_version=version,
            parent_consents__consent_granted=True,
            parent_consents__withdrawn_at__isnull=False,
        ).exclude(parent_consents__privacy_notice_version=version, parent_consents__consent_granted=True).first()
        if next_child:
            return redirect("accounts:parent_consent", student_id=next_child.pk)
        return redirect("accounts:parent_dashboard")
    if request.method == "POST":
        if request.POST.get("consent_granted") != "yes":
            messages.error(request, "Please provide the required parent/guardian confirmation to continue.")
        else:
            ParentConsent.objects.create(
                parent=request.user, student=student,
                privacy_notice_version=version, consent_granted=True,
                guardian_relationship=request.POST.get("guardian_relationship", "").strip(),
                verification_method="Authenticated parent account; guardian self-attestation",
                class_recording_consent=request.POST.get("class_recording_consent") == "on",
                promotional_media_consent=request.POST.get("promotional_media_consent") == "on",
                third_party_optional_consent=request.POST.get("third_party_optional_consent") == "on",
                granted_at=timezone.now(),
            )
            return redirect("accounts:parent_dashboard")
    return render(request, "parent_portal/consent.html", {"student": student, "privacy_notice_version": version})
