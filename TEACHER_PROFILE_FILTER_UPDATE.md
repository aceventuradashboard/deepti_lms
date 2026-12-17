# Teacher Profile Filter Update

## Changes
- Replaced the separate month/day filter panel with one compact Class Activity filter panel.
- Added Student, Month, and Specific Date filters.
- Filters apply together to the teacher's class history, uploaded notes, and remarks.
- Selecting a specific date clears the month filter; selecting a month clears the specific date.
- Added a matching-session count and a clear-filters action.
- Added teacher and student LiveKit join/leave timestamps to the class history table.
- Updated uploaded-note count to reflect the filtered sessions.

## Files changed
- `apps/teachers/views/admin_views.py`
- `templates/admin_portal/teachers/detail.html`

## Database
No model changes or migrations are required.

## Validation
Python syntax compilation passed for `apps/teachers/views/admin_views.py`. A Django runtime/template check was not run in this environment because Django is not installed here.
