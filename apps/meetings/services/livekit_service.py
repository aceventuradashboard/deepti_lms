
from datetime import timedelta
from uuid import uuid4

from asgiref.sync import async_to_sync
from django.conf import settings
from livekit import api

from apps.meetings.models import TeacherRoom


class LiveKitConfigurationError(Exception):
    """LiveKit credentials are missing or invalid."""


class LiveKitServiceError(Exception):
    """LiveKit server operation failed."""


def get_livekit_config():
    url = getattr(settings, "LIVEKIT_URL", "").strip()
    api_key = getattr(settings, "LIVEKIT_API_KEY", "").strip()
    api_secret = getattr(settings, "LIVEKIT_API_SECRET", "").strip()

    missing = []

    if not url:
        missing.append("LIVEKIT_URL")
    if not api_key:
        missing.append("LIVEKIT_API_KEY")
    if not api_secret:
        missing.append("LIVEKIT_API_SECRET")

    if missing:
        raise LiveKitConfigurationError(
            "Missing configuration: " + ", ".join(missing)
        )

    if url.startswith("wss://"):
        api_url = url.replace("wss://", "https://", 1)
    elif url.startswith("ws://"):
        api_url = url.replace("ws://", "http://", 1)
    elif url.startswith(("https://", "http://")):
        api_url = url
    else:
        raise LiveKitConfigurationError(
            "LIVEKIT_URL must start with wss:// or https://"
        )

    return api_url.rstrip("/"), api_key, api_secret


async def create_remote_room(room_name):
    api_url, api_key, api_secret = get_livekit_config()

    async with api.LiveKitAPI(
        url=api_url,
        api_key=api_key,
        api_secret=api_secret,
    ) as livekit_api:
        return await livekit_api.room.create_room(
            api.CreateRoomRequest(
                name=room_name,
                empty_timeout=300,
                max_participants=10,
            )
        )


def create_teacher_room(teacher, created_by=None):
    existing_room = TeacherRoom.objects.filter(
        teacher=teacher,
    ).first()

    if existing_room and existing_room.is_active:
        return existing_room, False

    room_name = (
        existing_room.room_name
        if existing_room
        else f"teacher-{teacher.pk}-{uuid4().hex[:12]}"
    )

    try:
        async_to_sync(create_remote_room)(room_name)
    except LiveKitConfigurationError:
        raise
    except Exception as exc:
        raise LiveKitServiceError(
            "Unable to create LiveKit classroom. "
            "Please verify your credentials and connection."
        ) from exc

    if existing_room:
        existing_room.is_active = True

        if created_by is not None:
            existing_room.created_by = created_by

        existing_room.save(
            update_fields=["is_active", "created_by", "updated_at"]
        )
        return existing_room, True

    room = TeacherRoom.objects.create(
        teacher=teacher,
        room_name=room_name,
        is_active=True,
        created_by=created_by,
    )

    return room, True


def generate_participant_token(
    room_name,
    identity,
    participant_name,
    can_publish=True,
    can_subscribe=True,
    ttl_minutes=None,
):
    _, api_key, api_secret = get_livekit_config()

    ttl = (
        ttl_minutes
        if ttl_minutes is not None
        else getattr(settings, "LIVEKIT_TOKEN_TTL_MINUTES", 45)
    )

    if ttl <= 0:
        raise ValueError("Token expiry must be greater than zero.")

    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(str(identity))
        .with_name(participant_name)
        .with_ttl(timedelta(minutes=ttl))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=can_publish,
                can_subscribe=can_subscribe,
                can_publish_data=True,
            )
        )
    )

    return token.to_jwt()


def create_session_room(session, teacher, created_by=None):
    """Create/reuse the isolated LiveKit room assigned to one ClassSession."""
    if session.livekit_room_name:
        return session.livekit_room_name

    room_name = f"teacher-{teacher.pk}-session-{session.pk}"
    try:
        async_to_sync(create_remote_room)(room_name)
    except LiveKitConfigurationError:
        raise
    except Exception as exc:
        # A retry after a successful LiveKit create but failed DB save can
        # encounter an already-existing room. The stable name makes retries safe.
        message = str(exc).lower()
        if "already exists" not in message and "already_exists" not in message:
            raise LiveKitServiceError(
                "Unable to prepare the LiveKit room for this session."
            ) from exc
    if session.livekit_room_name != room_name:
        session.livekit_room_name = room_name
        session.save(update_fields=["livekit_room_name", "updated_at"])
    return room_name


async def delete_remote_room(room_name):
    """Delete a LiveKit room and disconnect every participant in it."""
    api_url, api_key, api_secret = get_livekit_config()

    async with api.LiveKitAPI(
        url=api_url,
        api_key=api_key,
        api_secret=api_secret,
    ) as livekit_api:
        await livekit_api.room.delete_room(
            api.DeleteRoomRequest(room=room_name)
        )


def end_session_room(room_name):
    """Force-disconnect all participants from a completed class room."""
    if not room_name:
        return

    try:
        async_to_sync(delete_remote_room)(room_name)
    except Exception as exc:
        # Completion is persisted in Django first. The classroom status
        # endpoint remains the fallback if LiveKit room deletion fails.
        raise LiveKitServiceError(
            "The class was completed, but LiveKit could not close the room."
        ) from exc
