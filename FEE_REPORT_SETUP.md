# Simplified Fee Report – setup

## What changed

- Admin navigation now uses **Fee Report**.
- The report shows active student-course mappings in one table. Selecting a child opens the fee setup form.
- Fee generation continues to use the existing attendance calculation service.
- Admin enters the advance already paid offline in the statement form. The application no longer automatically reads/debits the Advance Ledger when approving this statement.
- Admin can configure bank details, UPI ID and QR image from the Fee Report page.
- After approval, Admin explicitly clicks **Send to Parent**. Django saves the statement status in the shared database, and the Parent Fee tab reads and displays sent statements immediately. The configured applicable date is shown to the parent as the payment due date; it does not trigger an automatic send.
- Parent uploads a receipt; Admin confirms or rejects it from the same fee report/detail view.
- Parent dashboard/course pages no longer show session-fee calculations.

## Apply database migration

From the Django project directory, activate the project's virtual environment and run:

```bash
python manage.py migrate billing
python manage.py check
```

## Sending a fee statement

1. Generate the statement from attendance.
2. Enter the offline advance already received and save the fee details.
3. Approve the statement.
4. Click **Send to Parent**. No scheduler, cron job, Celery worker or background process is required.
5. The parent can immediately see the bill in the Fee tab, pay offline using the displayed QR/bank details, and upload the receipt.
6. Admin opens the same fee report, views the receipt and confirms or rejects it.

## Important

- Keep the existing `.env` file local. It is intentionally not included in the updated ZIP; use the `.env` already on your machine or copy values from `.env.example`.
- The QR image and uploaded receipts are stored under Django `MEDIA_ROOT`. Ensure the media directory is backed up and served securely in production.
- This change was syntax-checked with Python compileall. Django runtime checks and database migrations could not be executed in this environment because Django is not installed here. Run the commands above in your project virtual environment before deployment.
