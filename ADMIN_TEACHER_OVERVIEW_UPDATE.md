# Admin dashboard and teacher profile update

## Changes

### Admin dashboard
- Replaced separate upcoming/completed/cancelled/missed class panels with one consolidated Today's Classes table.
- Added today's class, completed, remaining, cancelled and missed counts.
- Each row shows scheduled time, teacher, student, subject, attendance status and session status.
- Displays teacher/student LiveKit participant join and leave timestamps when participant logs exist.
- Counts in the summary are scoped to today's scheduled date.

### Teacher management
- Teacher names in the Teacher Management list now open the teacher profile directly.
- Extended the existing teacher profile; no duplicate profile model or session model was added.
- Added teacher phone number and note upload count.
- Added month and day filters for the session timetable/history.
- Session history includes session status, attendance, teacher/student participant in/out times, note count and remark status.
- Added a notes table with description, student, subject, session date, upload date and file link.
- Existing subject assignments, student mappings, weekly timetable slots, LiveKit room details and teacher remarks remain in place.

## Existing models reused
- `Teacher`, `TeacherSubject`
- `StudentSubjectTeacher`, `Student`
- `Timetable`, `TimetableSlot`, `ClassSession`
- `SessionAttendance`, `SessionRemark`, `SessionNote`
- `SessionParticipantLog`

## Database changes
No model fields or database schema changes were introduced, so no new migration is expected for these UI/view updates.

## Validation
Python source compilation completed with `python -m compileall -q apps config`.
A Django system check could not be run in this execution environment because Django is not installed here. Run `python manage.py check` and test the pages in the project's configured virtual environment before deploying.

## Security note
The packaged ZIP intentionally excludes the project's `.env` file and `.git` directory. Keep your existing local `.env` file; do not overwrite it with a shared archive.
