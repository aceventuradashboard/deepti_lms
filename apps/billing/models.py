
from decimal import Decimal
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class BillingCycleStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    GENERATED = "GENERATED", "Generated"
    APPROVED = "APPROVED", "Approved"
    NOTIFIED = "NOTIFIED", "Parent Notified"


class FeeStatementStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    APPROVED = "APPROVED", "Approved"
    NOTIFIED = "NOTIFIED", "Parent Notified"


class FeeLineType(models.TextChoices):
    CHARGE = "CHARGE", "Attended Session Charge"
    TEACHER_CANCELLATION = (
        "TEACHER_CANCELLATION",
        "Teacher Cancellation Deduction",
    )
    NOT_CHARGED = "NOT_CHARGED", "Not Charged"


class LedgerEntryType(models.TextChoices):
    CREDIT = "CREDIT", "Credit"
    DEBIT = "DEBIT", "Debit"


class LedgerSource(models.TextChoices):
    ENROLLMENT_ADVANCE = "ENROLLMENT_ADVANCE", "Enrollment Advance"
    PAYMENT_RECEIVED = "PAYMENT_RECEIVED", "Payment Received"
    ADVANCE_APPLIED = "ADVANCE_APPLIED", "Advance Applied to Fee"
    REFUND = "REFUND", "Refund"
    ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"


class BillingCycle(models.Model):
    """
    A billing period for one student-course-teacher assignment.

    The cycle can be any date range, not necessarily a calendar month.
    """

    academic_mapping = models.ForeignKey(
        "students.StudentSubjectTeacher",
        on_delete=models.PROTECT,
        related_name="billing_cycles",
    )

    start_date = models.DateField()
    end_date = models.DateField()

    # Admin selects when the parent should receive the fee notification.
    notification_date = models.DateField(
        null=True,
        blank=True,
    )
    notification_time = models.TimeField(null=True, blank=True)
    parent_message = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=BillingCycleStatus.choices,
        default=BillingCycleStatus.OPEN,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_billing_cycles",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billing_cycles"
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_mapping", "start_date", "end_date"],
                name="unique_mapping_billing_cycle",
            ),
        ]

    def clean(self):
        super().clean()

        if self.end_date < self.start_date:
            raise ValidationError({
                "end_date": "Cycle end date cannot be before start date."
            })

        if (
            self.notification_date
            and self.notification_date < self.end_date
        ):
            raise ValidationError({
                "notification_date": (
                    "Notification date cannot be before the cycle ends."
                )
            })

    def __str__(self):
        return (
            f"{self.academic_mapping.student} - "
            f"{self.academic_mapping.subject} "
            f"({self.start_date} to {self.end_date})"
        )


class FeeStatement(models.Model):
    """
    Admin-reviewable fee statement for one billing cycle.
    """

    billing_cycle = models.OneToOneField(
        BillingCycle,
        on_delete=models.PROTECT,
        related_name="statement",
    )

    gross_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cancellation_deduction = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    advance_applied = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    net_payable = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    status = models.CharField(
        max_length=20,
        choices=FeeStatementStatus.choices,
        default=FeeStatementStatus.DRAFT,
    )

    admin_remarks = models.TextField(blank=True)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_fee_statements",
    )

    approved_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "fee_statements"
        ordering = ["-created_at"]

    def clean(self):
        super().clean()

        if self.gross_amount < 0:
            raise ValidationError({
                "gross_amount": "Gross amount cannot be negative."
            })

        if self.cancellation_deduction < 0:
            raise ValidationError({
                "cancellation_deduction": (
                    "Cancellation deduction cannot be negative."
                )
            })

        if self.advance_applied < 0:
            raise ValidationError({
                "advance_applied": "Advance applied cannot be negative."
            })

        if self.advance_applied > (
            self.gross_amount - self.cancellation_deduction
        ):
            raise ValidationError({
                "advance_applied": (
                    "Advance applied cannot exceed the fee after deductions."
                )
            })

    def __str__(self):
        return f"Fee Statement - {self.billing_cycle}"


class FeeStatementSession(models.Model):
    """
    Records how each class session was treated in a fee statement.

    The session and fee are snapshotted so that later fee changes
    do not rewrite an already generated statement.
    """

    statement = models.ForeignKey(
        FeeStatement,
        on_delete=models.CASCADE,
        related_name="session_items",
    )

    session = models.OneToOneField(
        "scheduling.ClassSession",
        on_delete=models.PROTECT,
        related_name="fee_statement_item",
    )

    line_type = models.CharField(
        max_length=30,
        choices=FeeLineType.choices,
    )

    fee_per_session = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    description = models.CharField(
        max_length=255,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "fee_statement_sessions"
        ordering = ["session__scheduled_date"]

    def clean(self):
        super().clean()

        if self.fee_per_session < 0 or self.amount < 0:
            raise ValidationError(
                "Fee and line amounts cannot be negative."
            )

        if self.statement_id and self.session_id:
            statement_mapping = (
                self.statement.billing_cycle.academic_mapping_id
            )
            session_mapping = (
                self.session.timetable_slot.timetable.academic_mapping_id
            )

            if statement_mapping != session_mapping:
                raise ValidationError(
                    "This session does not belong to the statement's course."
                )

            cycle = self.statement.billing_cycle

            if not (
                cycle.start_date
                <= self.session.scheduled_date
                <= cycle.end_date
            ):
                raise ValidationError(
                    "This session falls outside the billing cycle."
                )

    def __str__(self):
        return (
            f"{self.session.scheduled_date} - "
            f"{self.get_line_type_display()}"
        )


class AdvanceLedger(models.Model):
    """
    Course-wise advance and payment ledger.

    CREDIT increases available advance.
    DEBIT reduces available advance.

    Amounts are always stored as positive numbers.
    """

    academic_mapping = models.ForeignKey(
        "students.StudentSubjectTeacher",
        on_delete=models.PROTECT,
        related_name="advance_entries",
    )

    statement = models.ForeignKey(
        FeeStatement,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )

    entry_type = models.CharField(
        max_length=10,
        choices=LedgerEntryType.choices,
    )

    source = models.CharField(
        max_length=30,
        choices=LedgerSource.choices,
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    transaction_date = models.DateField(default=timezone.localdate)

    reference = models.CharField(
        max_length=100,
        blank=True,
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_advance_entries",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "advance_ledger"
        ordering = ["transaction_date", "created_at"]

    def clean(self):
        super().clean()

        if self.amount <= 0:
            raise ValidationError({
                "amount": "Ledger amount must be greater than zero."
            })

        if self.statement_id:
            if (
                self.statement.billing_cycle.academic_mapping_id
                != self.academic_mapping_id
            ):
                raise ValidationError({
                    "statement": (
                        "Statement and ledger entry must belong to "
                        "the same student-course assignment."
                    )
                })

        if self.source == LedgerSource.ADVANCE_APPLIED:
            if self.entry_type != LedgerEntryType.DEBIT:
                raise ValidationError({
                    "entry_type": (
                        "Advance applied must be recorded as a debit."
                    )
                })

            if not self.statement_id:
                raise ValidationError({
                    "statement": (
                        "An advance application must reference a fee statement."
                    )
                })

    def __str__(self):
        return (
            f"{self.academic_mapping} - "
            f"{self.entry_type} - ₹{self.amount}"
        )

    @classmethod
    def get_balance(cls, academic_mapping):
        totals = cls.objects.filter(
            academic_mapping=academic_mapping
        ).values("entry_type").annotate(
            total=Sum("amount")
        )

        credits = Decimal("0.00")
        debits = Decimal("0.00")

        for item in totals:
            if item["entry_type"] == LedgerEntryType.CREDIT:
                credits = item["total"] or Decimal("0.00")
            elif item["entry_type"] == LedgerEntryType.DEBIT:
                debits = item["total"] or Decimal("0.00")

        return credits - debits


class FeePaymentStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    RECEIPT_SUBMITTED = "RECEIPT_SUBMITTED", "Receipt Submitted"
    PAID = "PAID", "Paid"
    REJECTED = "REJECTED", "Rejected"


class FeePayment(models.Model):
    """Parent receipt submission and Admin verification for an approved bill."""

    statement = models.OneToOneField(
        FeeStatement, on_delete=models.CASCADE, related_name="payment"
    )
    receipt = models.FileField(upload_to="fee_receipts/%Y/%m/", blank=True)
    transaction_reference = models.CharField(max_length=120, blank=True)
    parent_note = models.TextField(blank=True)
    status = models.CharField(
        max_length=24, choices=FeePaymentStatus.choices,
        default=FeePaymentStatus.RECEIPT_SUBMITTED,
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name="verified_fee_payments"
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.TextField(blank=True)

    class Meta:
        db_table = "fee_payments"
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"Payment receipt for {self.statement}"


class PaymentTransactionStatus(models.TextChoices):
    INITIATED = "INITIATED", "Initiated"
    PENDING = "PENDING", "Pending"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"
    EXPIRED = "EXPIRED", "Expired"


class PaymentTransaction(models.Model):
    """One PhonePe checkout attempt for one monthly fee statement."""

    statement = models.ForeignKey(
        FeeStatement, on_delete=models.PROTECT, related_name="gateway_transactions"
    )
    merchant_order_id = models.CharField(max_length=64, unique=True, db_index=True)
    phonepe_order_id = models.CharField(max_length=80, blank=True)
    transaction_id = models.CharField(max_length=100, blank=True, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paise = models.PositiveBigIntegerField()
    status = models.CharField(
        max_length=16, choices=PaymentTransactionStatus.choices,
        default=PaymentTransactionStatus.INITIATED, db_index=True,
    )
    payment_mode = models.CharField(max_length=40, blank=True)
    redirect_url = models.URLField(max_length=1000, blank=True)
    gateway_response = models.JSONField(default=dict, blank=True)
    status_response = models.JSONField(default=dict, blank=True)
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billing_payment_transactions"
        ordering = ["-initiated_at"]

    def __str__(self):
        return f"{self.merchant_order_id} - {self.get_status_display()}"


class FeeReceipt(models.Model):
    """Receipt header: one generated receipt for each successful gateway order."""

    receipt_number = models.CharField(max_length=32, unique=True, blank=True)
    payment_transaction = models.OneToOneField(
        PaymentTransaction, on_delete=models.PROTECT, related_name="receipt"
    )
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT, related_name="fee_receipts"
    )
    parent = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="fee_receipts"
    )
    payment_date = models.DateTimeField(default=timezone.now)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_mode = models.CharField(max_length=40, default="PhonePe")
    transaction_reference = models.CharField(max_length=100, blank=True)
    academic_year = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_fee_receipts"
        ordering = ["-payment_date"]

    def save(self, *args, **kwargs):
        creating = self.pk is None
        if creating and not self.receipt_number:
            # Keep the temporary value within receipt_number's 32-character limit.
            self.receipt_number = f"TMP-{uuid.uuid4().hex[:20]}"
        super().save(*args, **kwargs)
        if creating and self.receipt_number.startswith("TMP-"):
            year = timezone.localtime(self.payment_date).year
            self.receipt_number = f"LMS-{year}-{self.pk:06d}"
            type(self).objects.filter(pk=self.pk).update(receipt_number=self.receipt_number)

    def __str__(self):
        return self.receipt_number or f"Receipt #{self.pk or 'new'}"


class FeeReceiptDetail(models.Model):
    """Receipt line item linked to the monthly statement being settled."""

    receipt = models.ForeignKey(
        FeeReceipt, on_delete=models.CASCADE, related_name="details"
    )
    statement = models.ForeignKey(
        FeeStatement, on_delete=models.PROTECT, related_name="receipt_details"
    )
    billing_period_start = models.DateField()
    billing_period_end = models.DateField()
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    advance_applied = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "billing_fee_receipt_details"
        ordering = ["billing_period_start", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["receipt", "statement"], name="unique_receipt_statement_detail"
            )
        ]

    def __str__(self):
        return f"{self.receipt.receipt_number} - {self.billing_period_start:%b %Y}"


class PaymentInstructions(models.Model):
    """Bank transfer and QR instructions shown to parents for approved bills."""
    account_name = models.CharField(max_length=160, blank=True)
    bank_name = models.CharField(max_length=160, blank=True)
    account_number = models.CharField(max_length=80, blank=True)
    ifsc_code = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=160, blank=True)
    upi_id = models.CharField(max_length=120, blank=True)
    qr_code = models.FileField(upload_to="fee_payment_qr/", blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "fee_payment_instructions"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
