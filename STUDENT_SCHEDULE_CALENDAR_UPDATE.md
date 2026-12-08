# Student schedule calendar update

## Behaviour
- Edit Student loads all saved class sessions for every assigned subject/teacher mapping.
- Calendar navigation can move through previous and future months and marks Scheduled, Completed, Cancelled, Missed and Started sessions.
- Existing completed/cancelled/missed sessions are historical records and are read-only.
- Upcoming Scheduled sessions can be rescheduled or have their times changed.
- New dates can be added within the mapping validity range.
- Removing a course assignment with session history archives it and cancels only future scheduled sessions; it does not cascade-delete history.
- Saving a schedule never cancels omitted sessions automatically. Cancellation must be an explicit operation elsewhere in the admin workflow.
- Database uniqueness and server-side duplicate checks prevent duplicate classes for the same mapping/date.

## Database
No new migration is required; this update uses existing Timetable, TimetableSlot and ClassSession records.
