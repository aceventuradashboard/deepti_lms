"""Verified, idempotent LiveKit webhook processing.

Configure LiveKit to POST to /meetings/webhooks/livekit/ over HTTPS.
The raw request body is passed to LiveKit's WebhookReceiver for signature
and SHA-256 verification before any database changes are made.
"""

import logging
from datetime import datetime, timezone as datetime_timezone

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from livekit import api

from apps.meetings.models import LiveKitWebhookReceipt, SessionParticipantLog
from apps.scheduling.models import ClassSession

logger = logging.getLogger(__name__)
MAX_WEBHOOK_BODY_BYTES = 1_048_576


def _event_timestamp(event):
    timestamp = getattr(event, "created_at", 0)
    if timestamp:
        return datetime.fromtimestamp(timestamp, tz=datetime_timezone.utc)
    return timezone.now()


def _expected_participant(session, identity):
    mapping = session.timetable_slot.timetable.academic_mapping
    teacher_identity = f"teacher-{mapping.teacher_id}-session-{session.pk}"
    student_identity = f"student-{mapping.student_id}-session-{session.pk}"

    if identity == teacher_identity:
        return "TEACHER", mapping.teacher.user.get_full_name() or mapping.teacher.user.email
    if identity == student_identity:
        student_name = f"{mapping.student.first_name} {mapping.student.last_name}".strip()
        return "STUDENT", student_name
    return None, ""


@method_decorator(csrf_exempt, name="dispatch")
class LiveKitWebhookView(View):
    """Accept only signed LiveKit events and safely process duplicate retries."""

    http_method_names = ["post"]

    def post(self, request):
        if request.content_length and request.content_length > MAX_WEBHOOK_BODY_BYTES:
            return HttpResponse(status=413)

        api_key = getattr(settings, "LIVEKIT_API_KEY", "").strip()
        api_secret = getattr(settings, "LIVEKIT_API_SECRET", "").strip()
        auth_header = request.headers.get("Authorization", "")

        if not api_key or not api_secret or not auth_header:
            logger.error("LiveKit webhook rejected: missing server configuration or Authorization header.")
            return HttpResponse(status=401)

        try:
            raw_body = request.body.decode("utf-8")
            receiver = api.WebhookReceiver(api.TokenVerifier(api_key, api_secret))
            event = receiver.receive(raw_body, auth_header)
        except Exception:
            logger.warning("LiveKit webhook signature or payload verification failed.", exc_info=True)
            return HttpResponse(status=401)

        event_id = getattr(event, "id", "")
        event_type = getattr(event, "event", "")
        if not event_id or not event_type:
            return HttpResponse(status=400)

        event_time = _event_timestamp(event)
        room_name = getattr(getattr(event, "room", None), "name", "")
        participant = getattr(event, "participant", None)
        identity = getattr(participant, "identity", "") if participant else ""

        try:
            with transaction.atomic():
                receipt, created = LiveKitWebhookReceipt.objects.get_or_create(
                    event_id=event_id,
                    defaults={"event_type": event_type},
                )
                if not created:
                    return JsonResponse({"success": True, "duplicate": True})

                if room_name:
                    session = (
                        ClassSession.objects.select_for_update()
                        .select_related(
                            "timetable_slot__timetable__academic_mapping__teacher__user",
                            "timetable_slot__timetable__academic_mapping__student",
                        )
                        .filter(livekit_room_name=room_name)
                        .first()
                    )
                else:
                    session = None

                if session and event_type in ("participant_joined", "participant_left", "participant_connection_aborted"):
                    role, participant_name = _expected_participant(session, identity)

                    # Only identities issued by this LMS for this exact session
                    # are allowed to create attendance timing records.
                    if role:
                        if event_type == "participant_joined":
                            previous_open = SessionParticipantLog.objects.filter(
                                session=session,
                                participant_identity=identity,
                                left_at__isnull=True,
                            ).order_by("-joined_at").first()
                            if previous_open:
                                previous_open.close(event_time)

                            SessionParticipantLog.objects.create(
                                session=session,
                                participant_identity=identity,
                                participant_name=participant_name,
                                participant_role=role,
                                joined_at=event_time,
                            )
                        else:
                            open_log = SessionParticipantLog.objects.filter(
                                session=session,
                                participant_identity=identity,
                                left_at__isnull=True,
                            ).order_by("-joined_at").first()
                            if open_log:
                                open_log.close(event_time)

                elif session and event_type == "room_finished":
                    for open_log in SessionParticipantLog.objects.filter(
                        session=session,
                        left_at__isnull=True,
                    ).iterator():
                        open_log.close(event_time)

                receipt.processed_at = timezone.now()
                receipt.save(update_fields=["processed_at"])

        except Exception:
            # Returning a non-2xx asks LiveKit to retry transient processing
            # failures. The unique event ID prevents duplicate records.
            logger.exception("Failed to process LiveKit webhook event %s.", event_id)
            return HttpResponse(status=500)

        return JsonResponse({"success": True})
