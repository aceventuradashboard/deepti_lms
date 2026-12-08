from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.attendance.models import AttendanceStatus
from apps.scheduling.models import ClassSession, ClassSessionStatus
from apps.billing.models import (
    AdvanceLedger,
    BillingCycle,
    BillingCycleStatus,
    FeeLineType,
    FeeStatement,
    FeeStatementSession,
    FeeStatementStatus,
    LedgerEntryType,
    LedgerSource,
)

ZERO = Decimal("0.00")


def available_advance(mapping, exclude_statement_id=None):
    """Return ledger balance less advance reserved by other draft statements."""
    balance = AdvanceLedger.get_balance(mapping)
    drafts = FeeStatement.objects.filter(
        billing_cycle__academic_mapping=mapping,
        status=FeeStatementStatus.DRAFT,
    )
    if exclude_statement_id:
        drafts = drafts.exclude(pk=exclude_statement_id)
    reserved = drafts.aggregate(total=Sum("advance_applied"))["total"] or ZERO
    return max(balance - reserved, ZERO)


@transaction.atomic
def generate_fee_statement(billing_cycle):
    """Calculate a monthly statement using only attended, non-cancelled sessions."""
    cycle = (
        BillingCycle.objects.select_for_update()
        .select_related("academic_mapping")
        .get(pk=billing_cycle.pk)
    )
    mapping = cycle.academic_mapping

    if mapping.fee_per_session is None or mapping.fee_per_session < ZERO:
        raise ValidationError(
            "Set a valid fee per attended session in the student enrolment."
        )

    statement, _ = FeeStatement.objects.get_or_create(
        billing_cycle=cycle,
        defaults={
            "gross_amount": ZERO,
            "cancellation_deduction": ZERO,
            "advance_applied": ZERO,
            "net_payable": ZERO,
            "status": FeeStatementStatus.DRAFT,
        },
    )
    statement = FeeStatement.objects.select_for_update().get(pk=statement.pk)

    if statement.status != FeeStatementStatus.DRAFT:
        raise ValidationError("Only draft fee statements can be recalculated.")

    sessions = list(
        ClassSession.objects.filter(
            timetable_slot__timetable__academic_mapping=mapping,
            scheduled_date__range=(cycle.start_date, cycle.end_date),
        )
        .select_related("timetable_slot__timetable")
        .prefetch_related("attendance")
        .order_by("scheduled_date", "start_time")
    )

    session_ids = [session.pk for session in sessions]
    used_elsewhere = FeeStatementSession.objects.filter(
        session_id__in=session_ids
    ).exclude(statement=statement)
    if used_elsewhere.exists():
        raise ValidationError(
            "One or more sessions are already included in another fee statement. "
            "Check for overlapping billing periods."
        )

    statement.session_items.all().delete()

    fee = mapping.fee_per_session
    line_items = []
    present_count = 0

    for session in sessions:
        attendance = getattr(session, "attendance", None)
        is_present = (
            session.status != ClassSessionStatus.CANCELLED
            and attendance is not None
            and attendance.status == AttendanceStatus.PRESENT
        )

        if is_present:
            present_count += 1

        line_items.append(
            FeeStatementSession(
                statement=statement,
                session=session,
                line_type=FeeLineType.CHARGE if is_present else FeeLineType.NOT_CHARGED,
                fee_per_session=fee,
                amount=fee if is_present else ZERO,
                description="Attended session" if is_present else "",
            )
        )

    if line_items:
        FeeStatementSession.objects.bulk_create(line_items)

    compensation = fee * present_count
    advance_to_apply = min(
        compensation,
        available_advance(mapping, exclude_statement_id=statement.pk),
    )

    statement.gross_amount = compensation
    # Retained only for compatibility with the existing database column.
    # Cancellation deductions are no longer part of fee calculation.
    statement.cancellation_deduction = ZERO
    statement.advance_applied = advance_to_apply
    statement.net_payable = max(compensation - advance_to_apply, ZERO)
    statement.save()

    cycle.status = BillingCycleStatus.GENERATED
    cycle.save(update_fields=["status", "updated_at"])
    return statement


@transaction.atomic
def approve_fee_statement(statement, approved_by):
    """Approve a reviewed statement and debit its applied advance exactly once."""
    statement = (
        FeeStatement.objects.select_for_update()
        .select_related("billing_cycle__academic_mapping")
        .get(pk=statement.pk)
    )

    if statement.status != FeeStatementStatus.DRAFT:
        raise ValidationError("Only draft fee statements can be approved.")

    cycle = statement.billing_cycle
    if cycle.status != BillingCycleStatus.GENERATED:
        raise ValidationError("Generate the fee statement before approving it.")
    if not cycle.notification_date:
        raise ValidationError("Select the date when the parent should receive this statement.")

    if statement.gross_amount < ZERO or statement.advance_applied < ZERO:
        raise ValidationError("Fee amounts cannot be negative.")
    if statement.cancellation_deduction != ZERO:
        statement.cancellation_deduction = ZERO
    if statement.advance_applied > statement.gross_amount:
        raise ValidationError("Applied advance cannot exceed this month's compensation.")
    if statement.net_payable < ZERO:
        raise ValidationError("The payable amount cannot be negative.")

    mapping = cycle.academic_mapping
    existing_debit = AdvanceLedger.objects.filter(
        statement=statement,
        source=LedgerSource.ADVANCE_APPLIED,
        entry_type=LedgerEntryType.DEBIT,
    ).exists()
    if existing_debit:
        raise ValidationError("Advance has already been applied to this statement.")

    current_balance = max(AdvanceLedger.get_balance(mapping), ZERO)
    if statement.advance_applied > current_balance:
        raise ValidationError(
            "The available advance changed after this statement was generated. "
            "Recalculate the draft before approving it."
        )

    if statement.advance_applied > ZERO:
        AdvanceLedger.objects.create(
            academic_mapping=mapping,
            statement=statement,
            entry_type=LedgerEntryType.DEBIT,
            source=LedgerSource.ADVANCE_APPLIED,
            amount=statement.advance_applied,
            transaction_date=timezone.localdate(),
            notes=f"Advance applied to fee period {cycle.start_date:%d %b %Y} - {cycle.end_date:%d %b %Y}.",
            created_by=approved_by,
        )

    statement.status = FeeStatementStatus.APPROVED
    statement.approved_by = approved_by
    statement.approved_at = timezone.now()
    statement.save(
        update_fields=[
            "cancellation_deduction",
            "status",
            "approved_by",
            "approved_at",
            "updated_at",
        ]
    )

    cycle.status = BillingCycleStatus.APPROVED
    cycle.save(update_fields=["status", "updated_at"])
    return statement
