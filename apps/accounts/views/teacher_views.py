
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.generic import TemplateView
from django.shortcuts import get_object_or_404
from django.core.paginator import Paginator
from django.db.models import Q, Prefetch

from apps.accounts.permissions import TeacherRequiredMixin
from apps.teachers.models import Teacher
from apps.scheduling.models import ClassSession
from apps.students.models import Student, StudentSubjectTeacher


# ==========================================================
# TEACHER DASHBOARD
# ==========================================================

class TeacherDashboardView(TeacherRequiredMixin, TemplateView):

    template_name = "teacher_portal/dashboard.html"

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        teacher = Teacher.objects.filter(
            user=self.request.user,
            is_active=True
        ).first()

        today = timezone.localdate()

        if not teacher:

            context.update({
                "teacher_profile": None,
                "today_sessions": [],
                "total_today": 0,
                "completed_today": 0,
                "upcoming_today": 0,
            })

            return context

        sessions = (
            ClassSession.objects.filter(
                timetable_slot__timetable__academic_mapping__teacher=teacher,
                timetable_slot__timetable__academic_mapping__is_active=True,
                timetable_slot__timetable__is_active=True,
                timetable_slot__is_active=True,
                scheduled_date=today,
            )
            .select_related(
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__subject",
                "timetable_slot__timetable__academic_mapping__teacher__user",
            )
            .order_by("start_time")
        )

        session_data = []

        for session in sessions:

            mapping = (
                session.timetable_slot
                .timetable
                .academic_mapping
            )

            session_data.append({
                "session": session,
                "student": mapping.student,
                "subject": mapping.subject,
            })

        context.update({
            "teacher_profile": teacher,
            "today_sessions": session_data,
            "total_today": len(session_data),

            "completed_today": sum(
                1 for item in session_data
                if item["session"].status == "COMPLETED"
            ),

            "upcoming_today": sum(
                1 for item in session_data
                if item["session"].status in ["SCHEDULED", "STARTED"]
            ),
        })

        return context


# ==========================================================
# TEACHER TIMETABLE
# ==========================================================

class TeacherTimetableView(TeacherRequiredMixin, TemplateView):

    template_name = "teacher_portal/timetable.html"

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        teacher = Teacher.objects.filter(
            user=self.request.user,
            is_active=True
        ).first()

        today = timezone.localdate()

        view_type = self.request.GET.get("view", "week")

        if view_type not in ["day", "week"]:
            view_type = "week"

        selected_date = parse_date(
            self.request.GET.get("date", "")
        ) or today

        if not teacher:

            context.update({
                "teacher_profile": None,
                "sessions_by_day": [],
                "total_sessions": 0,
                "completed_sessions": 0,
                "scheduled_sessions": 0,
                "cancelled_sessions": 0,
                "view_type": view_type,
                "selected_date": selected_date,
            })

            return context

        if view_type == "day":

            start_date = selected_date
            end_date = selected_date

            previous_date = selected_date - timedelta(days=1)
            next_date = selected_date + timedelta(days=1)

        else:

            start_date = selected_date - timedelta(
                days=selected_date.weekday()
            )

            end_date = start_date + timedelta(days=6)

            previous_date = start_date - timedelta(days=7)
            next_date = start_date + timedelta(days=7)

        sessions = (
            ClassSession.objects.filter(
                timetable_slot__timetable__academic_mapping__teacher=teacher,
                timetable_slot__timetable__academic_mapping__is_active=True,
                timetable_slot__timetable__is_active=True,
                timetable_slot__is_active=True,
                scheduled_date__range=(start_date, end_date),
            )
            .select_related(
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__subject",
            )
            .order_by(
                "scheduled_date",
                "start_time"
            )
        )

        sessions_by_day = []

        current_date = start_date

        while current_date <= end_date:

            day_sessions = []

            for session in sessions:

                if session.scheduled_date == current_date:

                    mapping = (
                        session.timetable_slot
                        .timetable
                        .academic_mapping
                    )

                    day_sessions.append({
                        "session": session,
                        "student": mapping.student,
                        "subject": mapping.subject,
                    })

            sessions_by_day.append({
                "date": current_date,
                "sessions": day_sessions,
                "total": len(day_sessions),

                "completed": sum(
                    1 for item in day_sessions
                    if item["session"].status == "COMPLETED"
                ),
            })

            current_date += timedelta(days=1)

        session_list = list(sessions)

        context.update({

            "teacher_profile": teacher,

            "sessions_by_day": sessions_by_day,

            "total_sessions": len(session_list),

            "completed_sessions": sum(
                1 for s in session_list
                if s.status == "COMPLETED"
            ),

            "scheduled_sessions": sum(
                1 for s in session_list
                if s.status in ["SCHEDULED", "STARTED"]
            ),

            "cancelled_sessions": sum(
                1 for s in session_list
                if s.status == "CANCELLED"
            ),

            "view_type": view_type,
            "selected_date": selected_date,

            "start_date": start_date,
            "end_date": end_date,

            "previous_date": previous_date,
            "next_date": next_date,

            "today": today,
        })

        return context


# ==========================================================
# TEACHER STUDENT DIRECTORY
# ==========================================================

class TeacherStudentsView(TeacherRequiredMixin, TemplateView):

    template_name = "teacher_portal/students.html"

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        teacher = Teacher.objects.filter(
            user=self.request.user,
            is_active=True
        ).first()

        if not teacher:

            context.update({
                "teacher_profile": None,
                "students": [],
                "page_obj": None,
                "total_students": 0,
                "active_students": 0,
                "inactive_students": 0,
                "search": "",
                "status": "active",
            })

            return context

        search = self.request.GET.get(
            "search", ""
        ).strip()

        status = self.request.GET.get(
            "status", "active"
        )

        # Students actively assigned to this teacher.

        base_queryset = Student.objects.filter(
            academic_mappings__teacher=teacher,
            academic_mappings__is_active=True,
        ).distinct()

        total_students = base_queryset.count()

        active_students = base_queryset.filter(
            is_active=True
        ).count()

        inactive_students = base_queryset.filter(
            is_active=False
        ).count()

        students = base_queryset.prefetch_related(
            Prefetch(
                "academic_mappings",
                queryset=StudentSubjectTeacher.objects.filter(
                    teacher=teacher,
                    is_active=True
                ).select_related("subject"),
                to_attr="teacher_assignments"
            )
        )

        # Student status filter.

        if status == "active":

            students = students.filter(
                is_active=True
            )

        elif status == "inactive":

            students = students.filter(
                is_active=False
            )

        elif status == "all":

            pass

        else:

            status = "active"

            students = students.filter(
                is_active=True
            )

        # Search by student code, name or subject.

        if search:

            students = students.filter(
                Q(student_code__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(
                    academic_mappings__subject__subject_name__icontains=search
                )
            ).distinct()

        # Pagination.

        paginator = Paginator(
            students,
            12
        )

        page_obj = paginator.get_page(
            self.request.GET.get("page")
        )

        context.update({

            "teacher_profile": teacher,

            "students": page_obj,
            "page_obj": page_obj,

            "total_students": total_students,
            "active_students": active_students,
            "inactive_students": inactive_students,

            "search": search,
            "status": status,
        })

        return context


# ==========================================================
# TEACHER STUDENT PROFILE
# ==========================================================

class TeacherStudentProfileView(TeacherRequiredMixin, TemplateView):

    template_name = "teacher_portal/student_detail.html"

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        # --------------------------------------------------
        # TEACHER
        # --------------------------------------------------

        teacher = get_object_or_404(
            Teacher,
            user=self.request.user,
            is_active=True
        )

        # --------------------------------------------------
        # STUDENT
        # --------------------------------------------------

        student = get_object_or_404(
            Student,
            pk=self.kwargs["pk"],
            academic_mappings__teacher=teacher
        )

        # --------------------------------------------------
        # SUBJECT MAPPINGS
        # --------------------------------------------------

        mappings = StudentSubjectTeacher.objects.filter(
            student=student,
            teacher=teacher,
            is_active=True
        ).select_related(
            "subject"
        )

        # --------------------------------------------------
        # ALL STUDENT SESSIONS
        # Ascending chronological order
        # --------------------------------------------------

        all_sessions = (
            ClassSession.objects.filter(
                timetable_slot__timetable__academic_mapping__student=student,
                timetable_slot__timetable__academic_mapping__teacher=teacher,
            )
            .select_related(
                "timetable_slot",
                "timetable_slot__timetable__academic_mapping__subject",
                "timetable_slot__timetable__academic_mapping__student",
                "attendance",
            )
            .prefetch_related(
                "uploaded_notes"
            )
            .order_by(
                "scheduled_date",
                "start_time"
            )
        )

        today = timezone.localdate()

        # --------------------------------------------------
        # SINGLE DATE FILTER
        # Only filters the displayed session table.
        # --------------------------------------------------

        session_date_value = self.request.GET.get(
            "session_date", ""
        ).strip()

        session_date = (
            parse_date(session_date_value)
            if session_date_value else None
        )

        filtered_sessions = all_sessions

        if session_date:

            filtered_sessions = filtered_sessions.filter(
                scheduled_date=session_date
            )

        # --------------------------------------------------
        # COMPLETED SESSION STATISTICS
        # Always calculated from ALL sessions.
        # --------------------------------------------------

        completed_sessions = all_sessions.filter(
            status="COMPLETED"
        )

        present_count = completed_sessions.filter(
            attendance__status="PRESENT"
        ).count()

        absent_count = completed_sessions.filter(
            attendance__status="ABSENT"
        ).count()

        pending_count = completed_sessions.filter(
            attendance__isnull=True
        ).count()

        completed_count = completed_sessions.count()

        attendance_percentage = (
            round(
                present_count * 100 / completed_count,
                1
            )
            if completed_count else 0
        )

        # --------------------------------------------------
        # UPCOMING SESSIONS
        # --------------------------------------------------

        upcoming_sessions = all_sessions.filter(
            scheduled_date__gte=today,
            status="SCHEDULED"
        ).order_by(
            "scheduled_date",
            "start_time"
        )

        upcoming_count = upcoming_sessions.count()

        # --------------------------------------------------
        # SUBJECT-WISE TEACHING FEE
        # --------------------------------------------------

        fee_details = []

        for mapping in mappings:

            eligible_sessions = completed_sessions.filter(
                timetable_slot__timetable__academic_mapping=mapping,
                attendance__status="PRESENT"
            ).count()

            fee_per_session = mapping.fee_per_session or 0

            fee_details.append({

                "mapping": mapping,

                "present_sessions": eligible_sessions,

                "fee_per_session": fee_per_session,

                "total_fee": (
                    eligible_sessions * fee_per_session
                ),

            })

        total_fee = sum(
            item["total_fee"]
            for item in fee_details
        )

        # --------------------------------------------------
        # FINAL TEMPLATE CONTEXT
        # --------------------------------------------------

        context.update({

            "teacher_profile": teacher,

            "student": student,

            "mappings": mappings,

            # Filtered session table
            "sessions": filtered_sessions,

            # Single date filter
            "session_date_filter": session_date_value,

            # Current date for Today highlight
            "today": today,

            # Overall statistics
            "completed_count": completed_count,

            "present_count": present_count,

            "absent_count": absent_count,

            "pending_count": pending_count,

            "attendance_percentage": attendance_percentage,

            # Upcoming sessions
            "upcoming_count": upcoming_count,

            "upcoming_sessions": upcoming_sessions,

            # Teaching fee details
            "fee_details": fee_details,

            "total_fee": total_fee,

        })

        return context
