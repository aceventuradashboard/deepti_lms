
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.views import View

from apps.accounts.permissions import (
    AdminRequiredMixin,
    TeacherRequiredMixin,
    ParentRequiredMixin,
)
from apps.teachers.models import Teacher
from apps.students.models import Student
from apps.scheduling.models import ClassSession


class ClassroomContextMixin:
    template_name = "meetings/classroom.html"

    def get_session(self, session_id):
        return get_object_or_404(
            ClassSession.objects.select_related(
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__teacher__user",
                "timetable_slot__timetable__academic_mapping__subject",
            ),
            pk=session_id,
        )

    def render_classroom(self, request, session):
        return render(
            request,
            self.template_name,
            {
                "session": session,
                "student": (
                    session.timetable_slot
                    .timetable.academic_mapping.student
                ),
                "teacher": (
                    session.timetable_slot
                    .timetable.academic_mapping.teacher
                ),
                "subject": (
                    session.timetable_slot
                    .timetable.academic_mapping.subject
                ),
                "is_admin_classroom": (
                    request.user.role == "ADMIN"
                ),
                "is_teacher_classroom": request.user.role == "TEACHER",
                "participant_logs": session.participant_logs.all(),
            },
        )


class TeacherClassroomView(
    TeacherRequiredMixin,
    ClassroomContextMixin,
    View,
):
    def get(self, request, session_id):
        session = self.get_session(session_id)

        teacher = get_object_or_404(
            Teacher,
            user=request.user,
            is_active=True,
        )

        mapping = session.timetable_slot.timetable.academic_mapping

        if mapping.teacher_id != teacher.id:
            raise PermissionDenied

        return self.render_classroom(request, session)


class ParentClassroomView(
    ParentRequiredMixin,
    ClassroomContextMixin,
    View,
):
    def get(self, request, session_id):
        session = self.get_session(session_id)

        get_object_or_404(
            Student,
            pk=session.timetable_slot.timetable
            .academic_mapping.student_id,
            parent=request.user,
            is_active=True,
        )

        return self.render_classroom(request, session)


class AdminClassroomView(
    AdminRequiredMixin,
    ClassroomContextMixin,
    View,
):
    def get(self, request, session_id):
        session = self.get_session(session_id)
        return self.render_classroom(request, session)
