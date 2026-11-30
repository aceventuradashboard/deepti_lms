
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.core.exceptions import PermissionDenied

from apps.accounts.permissions import (
    TeacherRequiredMixin,
    AdminRequiredMixin,
)
from apps.teachers.models import Teacher
from apps.scheduling.models import (
    ClassSession,
    ClassSessionStatus,
)


def safe_return(request, fallback):
    return_url = request.POST.get("next", "")

    if return_url and url_has_allowed_host_and_scheme(
        return_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(return_url)

    return redirect(fallback)


class TeacherCancelSessionView(TeacherRequiredMixin, View):
    """
    Allows a teacher to cancel only their own scheduled sessions.
    A cancellation reason is mandatory.
    """

    http_method_names = ["post"]

    def post(self, request, session_id):

        reason = request.POST.get(
            "cancellation_reason", ""
        ).strip()

        if not reason:
            messages.error(
                request,
                "Please provide a cancellation reason."
            )
            return safe_return(
                request,
                "accounts:teacher_timetable"
            )

        if len(reason) > 5000:
            messages.error(
                request,
                "Cancellation reason is too long."
            )
            return safe_return(
                request,
                "accounts:teacher_timetable"
            )

        teacher = get_object_or_404(
            Teacher,
            user=request.user,
            is_active=True,
        )

        with transaction.atomic():

            session = get_object_or_404(
                ClassSession.objects.select_for_update().select_related(
                    "timetable_slot__timetable__academic_mapping__teacher"
                ),
                pk=session_id,
            )

            mapping = (
                session.timetable_slot
                .timetable
                .academic_mapping
            )

            # Ensure the logged-in teacher owns this session.
            if mapping.teacher_id != teacher.pk:
                raise PermissionDenied

            if session.status != ClassSessionStatus.SCHEDULED:
                messages.error(
                    request,
                    "Only scheduled classes can be cancelled."
                )
                return safe_return(
                    request,
                    "accounts:teacher_timetable"
                )

            session.status = ClassSessionStatus.CANCELLED
            session.cancellation_reason = reason
            session.cancelled_by = request.user
            session.cancelled_at = timezone.now()

            session.save(update_fields=[
                "status",
                "cancellation_reason",
                "cancelled_by",
                "cancelled_at",
                "updated_at",
            ])

        messages.success(
            request,
            "Class cancelled successfully. The student and parent will see the cancellation."
        )

        return safe_return(
            request,
            "accounts:teacher_timetable"
        )


class AdminRestoreSessionView(AdminRequiredMixin, View):
    """
    Allows an administrator to restore a cancelled session.
    The original schedule and cancellation reason are retained.
    """

    http_method_names = ["post"]

    def post(self, request, session_id):

        note = request.POST.get(
            "reinstatement_note", ""
        ).strip()

        if len(note) > 5000:
            messages.error(
                request,
                "Restoration note is too long."
            )
            return safe_return(
                request,
                "accounts:admin_dashboard"
            )

        with transaction.atomic():

            session = get_object_or_404(
                ClassSession.objects.select_for_update().select_related(
                    "timetable_slot__timetable__academic_mapping__student",
                    "timetable_slot__timetable__academic_mapping__teacher",
                ),
                pk=session_id,
            )

            if session.status != ClassSessionStatus.CANCELLED:
                messages.error(
                    request,
                    "Only cancelled sessions can be restored."
                )
                return safe_return(
                    request,
                    "accounts:admin_dashboard"
                )

            timetable = session.timetable_slot.timetable
            mapping = timetable.academic_mapping

            # Do not restore sessions whose underlying assignment
            # or timetable is inactive.
            if (
                not timetable.is_active
                or not session.timetable_slot.is_active
                or not mapping.is_active
                or not mapping.student.is_active
                or not mapping.teacher.is_active
                or not mapping.teacher.user.is_active
            ):
                messages.error(
                    request,
                    "This session cannot be restored because its timetable, assignment, student or teacher is inactive."
                )
                return safe_return(
                    request,
                    "accounts:admin_dashboard"
                )

            session.status = ClassSessionStatus.SCHEDULED
            session.reinstated_by = request.user
            session.reinstated_at = timezone.now()
            session.reinstatement_note = note

            # Keep cancellation_reason, cancelled_by and cancelled_at
            # as the record of why and when the session was cancelled.

            session.save(update_fields=[
                "status",
                "reinstated_by",
                "reinstated_at",
                "reinstatement_note",
                "updated_at",
            ])

        messages.success(
            request,
            "Session restored successfully. Its original date and time have been retained."
        )

        return safe_return(
            request,
            "accounts:admin_dashboard"
        )
