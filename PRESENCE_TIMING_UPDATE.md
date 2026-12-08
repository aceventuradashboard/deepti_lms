# LiveKit participant timing update

## Behaviour
- The classroom client records an authenticated `join` after `room.connect()` succeeds.
- Local development uses the authenticated Django presence endpoint (`LIVEKIT_WEBHOOK_ENABLED=False`).
- Production uses signed LiveKit webhooks (`LIVEKIT_WEBHOOK_ENABLED=True`) and must have the public HTTPS webhook URL configured in LiveKit.
- The attendance summary returns teacher/student first entry, latest exit, and active-connection state.
- The teacher attendance dialog refreshes timing data while open.
- On attendance confirmation, Django closes every still-open participant interval using one server-side completion timestamp.
- Django then deletes the session's LiveKit room to disconnect all participants.
- Parent classroom pages poll session status and disconnect/redirect when the session is completed.
- Parent course history and today's dashboard show teacher/student entry and exit times.

## Local settings
Keep `LIVEKIT_WEBHOOK_ENABLED=False` in the local `.env`. Restart Django after changing environment settings.

## Production settings
Set `LIVEKIT_WEBHOOK_ENABLED=True`, configure the LiveKit webhook to POST to `/meetings/webhooks/livekit/` over HTTPS, and use the same API key/secret configured in Django. Do not expose `.env` or credentials in source control.

## Database
No new model fields were introduced in this update; no new migration is required.
