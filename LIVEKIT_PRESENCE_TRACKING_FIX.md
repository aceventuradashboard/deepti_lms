# LiveKit participant timing fix

## Why the participant log table was empty

The previous classroom JavaScript connected to LiveKit but never sent a join/leave request to Django. The database model and summary endpoint existed, but nothing wrote `SessionParticipantLog` rows in local development.

The signed LiveKit webhook endpoint is also configured at `/meetings/webhooks/livekit/`. A LiveKit Cloud webhook cannot call `localhost`; it needs a publicly reachable HTTPS endpoint.

## Local development

Keep this in your local `.env`:

```env
LIVEKIT_WEBHOOK_ENABLED=False
```

With this setting, the classroom client posts authenticated join/leave events to Django after a successful LiveKit connection and on normal disconnect/page exit. This lets local testing write rows without exposing localhost to the internet.

No database migration is required for this fix.

## Production

Set:

```env
LIVEKIT_WEBHOOK_ENABLED=True
```

Configure the LiveKit project's webhook URL to:

```text
https://YOUR-DOMAIN/meetings/webhooks/livekit/
```

Use HTTPS and configure the webhook with the same LiveKit API key/secret as the Django application. The webhook view verifies the LiveKit Authorization signature and de-duplicates event IDs. In webhook mode, browser fallback callbacks are ignored to prevent duplicate rows.

Do not expose the Django development server to the public internet to receive webhooks. Deploy behind the production WSGI/ASGI server and HTTPS reverse proxy.

## Local verification

1. Start Django and sign in as the assigned teacher.
2. Start a scheduled class and wait until the LiveKit status says Connected.
3. Join from the assigned parent's account in another browser.
4. Query:

```sql
SELECT
    id,
    session_id,
    participant_identity,
    participant_name,
    participant_role,
    joined_at,
    left_at,
    duration_seconds
FROM public.session_participant_logs
ORDER BY id DESC;
```

5. Leave the student classroom. The student's `left_at` should be populated.
6. End the class from the teacher side. The teacher's open interval should be closed by the class-completion flow.

If no row is written, inspect the browser DevTools Network tab for the POST to `/meetings/session/<session_id>/presence/` and inspect the Django terminal for a 403/404/500 response.
