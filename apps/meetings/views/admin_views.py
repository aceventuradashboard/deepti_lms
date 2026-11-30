
import logging

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from apps.accounts.permissions import AdminRequiredMixin
from apps.teachers.models import Teacher

from apps.meetings.services.livekit_service import (
    create_teacher_room,
    LiveKitConfigurationError,
    LiveKitServiceError,
)

logger = logging.getLogger(__name__)


class CreateTeacherRoomView(AdminRequiredMixin, View):
    """
    Allows Admin to create a dedicated LiveKit classroom
    for an existing teacher.
    """

    http_method_names = ["post"]

    def post(self, request, teacher_id):

        teacher = get_object_or_404(
            Teacher.objects.select_related("user"),
            pk=teacher_id,
            is_active=True,
            user__is_active=True,
        )

        try:
            room, created = create_teacher_room(
                teacher=teacher,
                created_by=request.user,
            )

            if created:
                messages.success(
                    request,
                    f"LiveKit classroom successfully created for "
                    f"{teacher}. Room: {room.room_name}"
                )
            else:
                messages.info(
                    request,
                    f"This teacher already has an active LiveKit "
                    f"classroom: {room.room_name}"
                )

        except LiveKitConfigurationError as exc:
            logger.exception(
                "LiveKit configuration error for teacher ID %s",
                teacher.pk,
            )
            messages.error(
                request,
                f"LiveKit configuration error: {exc}"
            )

        except LiveKitServiceError as exc:
            logger.exception(
                "LiveKit service error for teacher ID %s",
                teacher.pk,
            )
            messages.error(request, str(exc))

        except Exception:
            logger.exception(
                "Unexpected error creating LiveKit room for teacher ID %s",
                teacher.pk,
            )
            messages.error(
                request,
                "An unexpected error occurred while creating "
                "the LiveKit classroom. Check the server logs."
            )

        return redirect(
            "teachers:teacher_update",
            pk=teacher.pk,
        )
