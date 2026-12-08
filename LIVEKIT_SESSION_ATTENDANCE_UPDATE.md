# LiveKit session rooms, participant timing, and mandatory attendance

This update is merged into the latest LMS project. It preserves the existing timetable workflow:
the admin configures the student/subject/teacher timetable, Django generates `ClassSession`
records, and the teacher starts an individual scheduled session from the dashboard.

## Room and session model

- `TeacherRoom` remains a one-to-one teacher-level room configuration generated from the teacher form.
- Each `ClassSession` receives its own isolated LiveKit room when the teacher presses **Start Class**.
- The session room name is stable (`teacher-<teacher-id>-session-<session-id>`) so a retry does not create a different room.
- This separation prevents two concurrent sessions for one teacher from sharing participants.

The teacher does not manually create sessions. Existing timetable generation remains the source of scheduled sessions.

## Participant time tracking

`SessionParticipantLog` stores every join/leave interval. Rejoining creates another interval.
The authoritative source is the signed LiveKit webhook endpoint, not browser-submitted timestamps.

Endpoint:
`POST /meetings/webhooks/livekit/`

The endpoint:
- verifies the `Authorization` JWT and raw-body SHA-256 using the official LiveKit Python SDK;
- rejects unverified payloads;
- maps only the LMS-issued teacher/student identities for the matching session room;
- deduplicates deliveries by LiveKit event ID;
- records `participant_joined`, `participant_left`, and `participant_connection_aborted`;
- closes any remaining open intervals when the teacher confirms class completion.

`LiveKitWebhookReceipt` records processed event IDs so LiveKit retries do not duplicate participant logs.

## Teacher end-class flow

- The teacher's Leave/End Class action opens the end-class confirmation.
- Choosing **No** closes the prompt and keeps the teacher in the call.
- Choosing **Yes** opens the required Present/Absent form.
- Escape is blocked while the mandatory attendance dialog is open.
- Attendance and completion are saved together in a database transaction.
- The server checks teacher ownership, session state, and duplicate attendance submissions.
- The dashboard attendance endpoint is disabled; attendance is confirmed from the classroom.
- Closing a browser tab cannot be technically prevented by a website. If the teacher closes the tab before confirming, the session remains STARTED and can be reopened to complete attendance. The browser's native leave warning is best-effort; backend state is authoritative.

## Local setup

1. Keep your existing local `.env` file. Do not replace it with `.env.example`.
2. Install requirements:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Add the following values to `.env`:

   ```dotenv
   LIVEKIT_URL=wss://<your-project>.livekit.cloud
   LIVEKIT_API_KEY=<your-api-key>
   LIVEKIT_API_SECRET=<your-api-secret>
   LIVEKIT_TOKEN_TTL_MINUTES=120
   ```

4. Apply database migrations:

   ```bash
   python manage.py migrate
   ```

5. Run Django locally and test with one teacher and one student.

## LiveKit webhook configuration

In LiveKit Cloud, create a webhook with the public HTTPS URL:

`https://<your-domain>/meetings/webhooks/livekit/`

Select at least:
- `participant_joined`
- `participant_left`
- `participant_connection_aborted`
- `room_finished`

The signing API key must belong to the same LiveKit project whose API key/secret are configured in Django.
For local testing, expose the local Django server through a secure HTTPS tunnel and configure that temporary HTTPS URL in LiveKit. A LiveKit Cloud webhook cannot call `localhost` directly.

## Before production

- Use separate LiveKit and Django credentials for local and production.
- Set `DJANGO_DEBUG=False`, production `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, and HTTPS reverse-proxy settings.
- Store secrets in the production environment/secret manager; never commit `.env`.
- Configure and test the HTTPS LiveKit webhook before real classes.
- Back up PostgreSQL before migrations.
- Test duplicate webhook delivery, student reconnects, browser/tab closure, missing student, concurrent sessions, and unauthorized cross-teacher access.
- Run Django's deployment checks in the production environment:

  ```bash
  python manage.py check --deploy
  ```

## Important testing note

This package is a code merge and implementation update. Run the local checks and end-to-end tests above before production deployment. Do not treat a successful ZIP extraction or migration as proof of production readiness.
