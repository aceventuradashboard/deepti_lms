from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="billingcycle", name="notification_time",
            field=models.TimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="billingcycle", name="parent_message",
            field=models.TextField(blank=True),
        ),
        migrations.CreateModel(
            name="FeePayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("receipt", models.FileField(upload_to="fee_receipts/%Y/%m/")),
                ("transaction_reference", models.CharField(blank=True, max_length=120)),
                ("parent_note", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("PENDING", "Pending"), ("RECEIPT_SUBMITTED", "Receipt Submitted"), ("PAID", "Paid"), ("REJECTED", "Rejected")], default="RECEIPT_SUBMITTED", max_length=24)),
                ("submitted_at", models.DateTimeField(auto_now_add=True)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                ("admin_note", models.TextField(blank=True)),
                ("statement", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="payment", to="billing.feestatement")),
                ("verified_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="verified_fee_payments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table": "fee_payments", "ordering": ["-submitted_at"]},
        ),
        migrations.CreateModel(
            name="PaymentInstructions",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("account_name", models.CharField(blank=True, max_length=160)),
                ("bank_name", models.CharField(blank=True, max_length=160)),
                ("account_number", models.CharField(blank=True, max_length=80)),
                ("ifsc_code", models.CharField(blank=True, max_length=20)),
                ("branch", models.CharField(blank=True, max_length=160)),
                ("upi_id", models.CharField(blank=True, max_length=120)),
                ("qr_code", models.FileField(blank=True, null=True, upload_to="fee_payment_qr/")),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "fee_payment_instructions"},
        ),
    ]
