
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.scheduling.models import ClassSession, ClassSessionStatus
from apps.attendance.models import AttendanceStatus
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


@transaction.atomic
def generate_fee_statement(billing_cycle):
    cycle = (
        BillingCycle.objects.select_for_update()
        .select_related("academic_mapping")
        .get(pk=billing_cycle.pk)
    )

    mapping = cycle.academic_mapping

    if mapping.fee_per_session is None:
        raise ValidationError(
            "Set the fee per session before generating the statement."
        )

    fee = mapping.fee_per_session

    if fee < ZERO:
        raise ValidationError("Fee per session cannot be negative.")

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

    statement = FeeStatement.objects.select_for_update().get(
        pk=statement.pk
    )

    if statement.status != FeeStatementStatus.DRAFT:
        raise ValidationError(
            "Only draft statements can be regenerated."
        )

    sessions = list(
        ClassSession.objects.filter(
            timetable_slot__timetable__academic_mapping=mapping,
            scheduled_date__range=(
                cycle.start_date,
                cycle.end_date,
            ),
        )
        .select_related(
            "cancelled_by",
            "timetable_slot__timetable",
        )
        .prefetch_related("attendance")
        .order_by("scheduled_date", "start_time")
    )

    session_ids = [session.pk for session in sessions]

    already_used = (
        FeeStatementSession.objects.filter(
            session_id__in=session_ids
        )
        .exclude(statement=statement)
    )

    if already_used.exists():
        raise ValidationError(
            "One or more sessions already belong to another fee "
            "statement. Check for overlapping billing cycles."
        )

    statement.session_items.all().delete()

    gross_amount = ZERO
    cancellation_deduction = ZERO
    line_items = []

    for session in sessions:
        attendance = getattr(session, "attendance", None)

        cancelled_by = session.cancelled_by

        teacher_cancelled = (
            session.status == ClassSessionStatus.CANCELLED
            and cancelled_by is not None
            and getattr(cancelled_by, "role", None) == "TEACHER"
        )

        # Teacher cancellation is checked BEFORE attendance.
        if teacher_cancelled:
            line_items.append(
                FeeStatementSession(
                    statement=statement,
                    session=session,
                    line_type=FeeLineType.TEACHER_CANCELLATION,
                    fee_per_session=fee,
                    amount=fee,
                    description=(
                        session.cancellation_reason
                        or "Class cancelled by teacher."
                    ),
                )
            )

            gross_amount += fee
            cancellation_deduction += fee
            continue

        if attendance and attendance.status == AttendanceStatus.PRESENT:
            line_items.append(
                FeeStatementSession(
                    statement=statement,
                    session=session,
                    line_type=FeeLineType.CHARGE,
                    fee_per_session=fee,
                    amount=fee,
                    description="Student attended the class.",
                )
            )

            gross_amount += fee
            continue

        if attendance and attendance.status == AttendanceStatus.ABSENT:
            description = "Student absent. No fee charged."
        elif session.status == ClassSessionStatus.CANCELLED:
            description = "Class cancelled. No fee charged."
        elif session.status == ClassSessionStatus.MISSED:
            description = "Class marked missed. No fee charged."
        else:
            description = "No confirmed attendance. No fee charged."

        line_items.append(
            FeeStatementSession(
                statement=statement,
                session=session,
                line_type=FeeLineType.NOT_CHARGED,
                fee_per_session=fee,
                amount=ZERO,
                description=description,
            )
        )

    if line_items:
        FeeStatementSession.objects.bulk_create(line_items)

    amount_after_cancellations = (
        gross_amount - cancellation_deduction
    )

    statement.gross_amount = gross_amount
    statement.cancellation_deduction = cancellation_deduction
    statement.advance_applied = ZERO
    statement.net_payable = amount_after_cancellations
    statement.save()

    cycle.status = BillingCycleStatus.GENERATED
    cycle.save(update_fields=["status", "updated_at"])

    return statement


@transaction.atomic
def approve_fee_statement(statement, approved_by):
    statement = (
        FeeStatement.objects.select_for_update()
        .select_related("billing_cycle__academic_mapping")
        .get(pk=statement.pk)
    )

    if statement.status != FeeStatementStatus.DRAFT:
        raise ValidationError("Only draft statements can be approved.")

    cycle = statement.billing_cycle

    if cycle.status != BillingCycleStatus.GENERATED:
        raise ValidationError(
            "Generate the fee statement before approving it."
        )

    fee_after_cancellations = (
        statement.gross_amount - statement.cancellation_deduction
    )
    if statement.advance_applied < ZERO or statement.advance_applied > fee_after_cancellations:
        raise ValidationError("Offline advance amount is invalid.")
    statement.net_payable = fee_after_cancellations - statement.advance_applied

    statement.status = FeeStatementStatus.APPROVED
    statement.approved_by = approved_by
    statement.approved_at = timezone.now()
    statement.save()

    cycle.status = BillingCycleStatus.APPROVED
    cycle.save(update_fields=["status", "updated_at"])

    return statement
