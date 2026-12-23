
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views import View

from apps.accounts.models import UserRole
from apps.accounts.permissions import RoleRequiredMixin
from apps.meetings.models import SessionParticipantLog, TeacherRoom
from apps.meetings.services.livekit_service import (
    LiveKitConfigurationError,
    generate_participant_token,
)
from apps.scheduling.models import ClassSession, ClassSessionStatus


def get_session_queryset():
    return ClassSession.objects.select_related(
        "timetable_slot",
        "timetable_slot__timetable",
        "timetable_slot__timetable__academic_mapping",
        "timetable_slot__timetable__academic_mapping__student",
        "timetable_slot__timetable__academic_mapping__student__parent",
        "timetable_slot__timetable__academic_mapping__subject",
        "timetable_slot__timetable__academic_mapping__teacher",
        "timetable_slot__timetable__academic_mapping__teacher__user",
    )


def get_participant_details(request, session):
    mapping = session.timetable_slot.timetable.academic_mapping
    student = mapping.student
    teacher = mapping.teacher

    if request.user.role == UserRole.ADMIN:
        return {
            "identity": f"admin-{request.user.pk}-session-{session.pk}",
            "name": request.user.get_full_name() or request.user.email,
            "is_teacher": False,
            "is_admin": True,
        }

    if request.user.role == UserRole.TEACHER:
        if teacher.user_id != request.user.pk:
            return None

        return {
            "identity": f"teacher-{teacher.pk}-session-{session.pk}",
            "name": request.user.get_full_name() or request.user.email,
            "is_teacher": True,
            "is_admin": False,
        }

    if request.user.role == UserRole.PARENT:
        if student.parent_id != request.user.pk:
            return None

        student_name = (
            f"{student.first_name} {student.last_name}"
        ).strip()

        return {
            "identity": f"student-{student.pk}-session-{session.pk}",
            "name": student_name,
            "is_teacher": False,
            "is_admin": False,
        }

    return None


def validate_session(session):
    timetable = session.timetable_slot.timetable
    mapping = timetable.academic_mapping

    if not mapping.is_active:
        return "This student-subject-teacher assignment is inactive."

    if not mapping.student.is_active:
        return "This student account is inactive."

    if not mapping.teacher.is_active:
        return "This teacher account is inactive."

    if not mapping.teacher.user.is_active:
        return "The teacher login account is inactive."

    if not timetable.is_active:
        return "This timetable is inactive."

    if not session.timetable_slot.is_active:
        return "This timetable slot is inactive."

    if session.scheduled_date < timetable.valid_from:
        return "This class is outside the timetable validity period."

    if (
        timetable.valid_until
        and session.scheduled_date > timetable.valid_until
    ):
        return "This class is outside the timetable validity period."

    if session.status in (
        ClassSessionStatus.CANCELLED,
        ClassSessionStatus.COMPLETED,
        ClassSessionStatus.MISSED,
    ):
        return "This class is no longer available."

    return None


def get_session_access_window(session):
    timetable = session.timetable_slot.timetable
    timezone_name = timetable.timezone or "Asia/Kolkata"

    try:
        session_timezone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        session_timezone = timezone.get_current_timezone()

    start_at = datetime.combine(
        session.scheduled_date,
        session.start_time,
        tzinfo=session_timezone,
    )

    end_at = datetime.combine(
        session.scheduled_date,
        session.end_time,
        tzinfo=session_timezone,
    )

    if end_at <= start_at:
        end_at += timedelta(days=1)

    now = timezone.now().astimezone(session_timezone)

    return (
        now,
        start_at - timedelta(minutes=30),
        end_at + timedelta(minutes=30),
    )


class ParticipantTokenView(RoleRequiredMixin, View):
    allowed_roles = (
        UserRole.ADMIN,
        UserRole.TEACHER,
        UserRole.PARENT,
    )

    http_method_names = ["post"]

    def post(self, request, session_id):
        session = get_object_or_404(
            get_session_queryset(),
            pk=session_id,
        )

        participant = get_participant_details(request, session)

        if participant is None:
            return JsonResponse(
                {
                    "success": False,
                    "message": "You are not assigned to this class.",
                },
                status=403,
            )

        validation_error = validate_session(session)

        if validation_error:
            return JsonResponse(
                {"success": False, "message": validation_error},
                status=403,
            )

        try:
            now, access_start, access_end = get_session_access_window(
                session
            )
        except (TypeError, ValueError):
            return JsonResponse(
                {
                    "success": False,
                    "message": "The class schedule is invalid.",
                },
                status=400,
            )

        if not access_start <= now <= access_end:
            return JsonResponse(
                {
                    "success": False,
                    "message": (
                        "Classroom access is available from 30 minutes "
                        "before the scheduled start until 30 minutes "
                        "after the scheduled end."
                    ),
                },
                status=403,
            )

        is_teacher = participant["is_teacher"]
        is_admin = participant["is_admin"]

        # Parents can enter only after the teacher starts the class.
        # Admin can enter an eligible session independently.
        if (
            not is_teacher
            and not is_admin
            and session.status != ClassSessionStatus.STARTED
        ):
            return JsonResponse(
                {
                    "success": False,
                    "message": (
                        "The teacher must start the class before "
                        "the student can join."
                    ),
                },
                status=403,
            )

        mapping = session.timetable_slot.timetable.academic_mapping

        teacher_room = TeacherRoom.objects.filter(
            teacher=mapping.teacher,
            is_active=True,
        ).first()

        if not teacher_room or not session.livekit_room_name:
            return JsonResponse(
                {
                    "success": False,
                    "message": (
                        "The teacher's LiveKit classroom "
                        "has not been configured."
                    ),
                },
                status=404,
            )

        try:
            token = generate_participant_token(
                room_name=session.livekit_room_name,
                identity=participant["identity"],
                participant_name=participant["name"],
                can_publish=True,
                can_subscribe=True,
            )
        except LiveKitConfigurationError as exc:
            return JsonResponse(
                {"success": False, "message": str(exc)},
                status=500,
            )
        except Exception:
            return JsonResponse(
                {
                    "success": False,
                    "message": "Could not generate classroom access.",
                },
                status=502,
            )

        if (
            is_teacher
            and session.status == ClassSessionStatus.SCHEDULED
        ):
            session.status = ClassSessionStatus.STARTED
            session.started_at = timezone.now()
            session.save(
                update_fields=[
                    "status",
                    "started_at",
                    "updated_at",
                ]
            )

        return JsonResponse(
            {
                "success": True,
                "server_url": settings.LIVEKIT_URL,
                "token": token,
                "room_name": session.livekit_room_name,
                "participant_identity": participant["identity"],
                "participant_name": participant["name"],
                "session_id": session.pk,
                "role": request.user.role,
            }
        )


class SessionParticipantSummaryView(RoleRequiredMixin, View):
    allowed_roles = (UserRole.ADMIN, UserRole.TEACHER, UserRole.PARENT)
    http_method_names = ["get"]

    def get(self, request, session_id):
        session = get_object_or_404(get_session_queryset(), pk=session_id)
        participant = get_participant_details(request, session)
        if participant is None:
            return JsonResponse({"success": False}, status=403)
        logs = session.participant_logs.order_by("joined_at")
        summary = {}
        for role in ("TEACHER", "STUDENT"):
            rows = list(logs.filter(participant_role=role))
            summary[role.lower()] = {
                "time_in": timezone.localtime(rows[0].joined_at).strftime("%I:%M %p") if rows else None,
                "time_out": timezone.localtime(rows[-1].left_at).strftime("%I:%M %p") if rows and rows[-1].left_at else None,
            }
        return JsonResponse({"success": True, "participants": summary})


class ParticipantPresenceView(RoleRequiredMixin, View):
    """Record participant join/leave events from the authenticated classroom client.

    This endpoint is the local-development fallback because a LiveKit Cloud
    webhook cannot reach a developer's localhost URL. In production, enable
    LIVEKIT_WEBHOOK_ENABLED and use the signed LiveKit webhook as the source
    of truth to avoid duplicate event records.
    """
    allowed_roles = (UserRole.ADMIN, UserRole.TEACHER, UserRole.PARENT)
    http_method_names = ["post"]

    def post(self, request, session_id):
        if getattr(settings, "LIVEKIT_WEBHOOK_ENABLED", False):
            # Browser callbacks are intentionally ignored in production so
            # they cannot duplicate the signed webhook records.
            return JsonResponse({"success": True, "tracking_source": "livekit_webhook", "skipped": True})

        session = get_object_or_404(get_session_queryset(), pk=session_id)
        participant = get_participant_details(request, session)
        if participant is None:
            return JsonResponse({"success": False, "message": "You are not assigned to this class."}, status=403)

        event = request.POST.get("event", "").strip().lower()
        if event not in ("join", "leave"):
            return JsonResponse({"success": False, "message": "Invalid presence event."}, status=400)

        if event == "join":
            if session.status in (ClassSessionStatus.CANCELLED, ClassSessionStatus.COMPLETED, ClassSessionStatus.MISSED):
                return JsonResponse({"success": False, "message": "This class is no longer active."}, status=409)

            # Make repeated client callbacks idempotent while this connection is open.
            open_log = SessionParticipantLog.objects.filter(
                session=session,
                participant_identity=participant["identity"],
                left_at__isnull=True,
            ).order_by("-joined_at").first()

            if open_log:
                return JsonResponse({"success": True, "already_open": True})

            SessionParticipantLog.objects.create(
                session=session,
                participant_identity=participant["identity"],
                participant_name=participant["name"],
                participant_role=(
                    "TEACHER" if participant["is_teacher"]
                    else "ADMIN" if participant["is_admin"]
                    else "STUDENT"
                ),
                joined_at=timezone.now(),
            )
            return JsonResponse({"success": True, "event": "join"})

        open_log = SessionParticipantLog.objects.filter(
            session=session,
            participant_identity=participant["identity"],
            left_at__isnull=True,
        ).order_by("-joined_at").first()

        if open_log:
            open_log.close(timezone.now())

        return JsonResponse({"success": True, "event": "leave", "closed": bool(open_log)})


class ClassroomSessionStatusView(RoleRequiredMixin, View):
    """Allow a connected student to detect when the teacher ends class."""

    allowed_roles = (UserRole.ADMIN, UserRole.TEACHER, UserRole.PARENT)
    http_method_names = ["get"]

    def get(self, request, session_id):
        session = get_object_or_404(get_session_queryset(), pk=session_id)
        participant = get_participant_details(request, session)
        if participant is None:
            return JsonResponse({"success": False}, status=403)

        return JsonResponse({
            "success": True,
            "status": session.status,
            "ended": session.status in (
                ClassSessionStatus.COMPLETED,
                ClassSessionStatus.CANCELLED,
                ClassSessionStatus.MISSED,
            ),
            "redirect_url": (
                reverse("accounts:parent_dashboard")
                if request.user.role == UserRole.PARENT
                else reverse("accounts:teacher_dashboard")
                if request.user.role == UserRole.TEACHER
                else reverse("accounts:admin_dashboard")
            ),
        })
