# Fee Management and Report Management

## Fee Management workflow

1. The Admin creates or edits the student-course enrolment and records the advance amount received at enrolment.
2. The existing enrolment save flow records the advance in the course-wise `AdvanceLedger`.
3. Admin opens the student's Fee Management profile and selects a billing month.
4. The system creates a monthly billing period and calculates compensation from sessions marked Present only.
5. Teacher-cancelled, absent, missed and unmarked sessions are not charged.
6. Available enrolment advance is applied automatically. The remaining advance stays in the ledger.
7. Admin can edit the compensation, advance applied and payable amount before approval.
8. Admin selects the date and optional time when the statement should become visible to the parent.
9. Admin approves the statement.
10. The Parent Fee page checks the approved statement's selected date/time when the parent opens or refreshes the page. No scheduled command, cron job, Celery worker or background process is required.
11. Parent pays using the displayed payment instructions and uploads the receipt.
12. Admin reviews the receipt and confirms or rejects payment.

## Date-based parent visibility

Approved statements remain in `APPROVED` status. The parent portal queries approved statements whose sharing date/time has arrived. It does not require a command to update statement status. Previously shared `NOTIFIED` statements remain visible for backward compatibility.

This is portal availability on the selected date/time. It is not a push notification; parents see the statement when they open or refresh the portal.

## Report Management

- Fee Report: approved statements, amounts payable, receipt submissions and confirmed payments.
- Student Report: monthly student/course profiles, class dates and attendance.
- Teacher Report: daily availability and monthly teaching workload.

## Validation and deployment

- Django system checks passed in an isolated SQLite validation environment.
- All 15 existing Django tests passed.
- All changed templates loaded successfully, and all new report URLs reversed successfully.
- `makemigrations --check --dry-run` reported no model changes.
- No new database migration is required for these changes.
- Keep the existing `.env` file outside the shared ZIP and preserve your local configuration.
- Keep `MEDIA_ROOT` storage backed up because parent receipts and payment QR images are stored there.
