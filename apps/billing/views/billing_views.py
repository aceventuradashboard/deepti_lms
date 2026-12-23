
from decimal import Decimal, InvalidOperation
from datetime import datetime

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.http import FileResponse, Http404, JsonResponse, HttpResponseBadRequest
from django.utils.dateparse import parse_date, parse_time
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse
from urllib.parse import urlencode
import json
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum, Count

from apps.accounts.permissions import role_required
from apps.billing.models import (
    BillingCycle,
    BillingCycleStatus,
    FeeLineType,
    FeeStatement,
    FeeStatementStatus,
    FeePayment,
    FeePaymentStatus,
    PaymentInstructions,
    AdvanceLedger,
    PaymentTransaction,
    PaymentTransactionStatus,
    FeeReceipt,
)
from apps.billing.services import (
    generate_fee_statement,
    approve_fee_statement,
    available_advance,
)
from apps.students.models import Student, StudentSubjectTeacher


@role_required("ADMIN")
def billing_cycle_list(request):
    """Single monthly workspace for reviewing all student fee cycles."""
    from django.db.models import Sum, Count

    instructions = PaymentInstructions.get_solo()
    if request.method == "POST" and request.POST.get("form_type") == "create_cycle":
        return create_billing_cycle(request)

    if request.method == "POST" and request.POST.get("form_type") == "payment_instructions":
        instructions.account_name = request.POST.get("account_name", "").strip()
        instructions.bank_name = request.POST.get("bank_name", "").strip()
        instructions.account_number = request.POST.get("account_number", "").strip()
        instructions.ifsc_code = request.POST.get("ifsc_code", "").strip()
        instructions.branch = request.POST.get("branch", "").strip()
        instructions.upi_id = request.POST.get("upi_id", "").strip()
        if request.FILES.get("qr_code"):
            instructions.qr_code = request.FILES["qr_code"]
        instructions.save()
        messages.success(request, "Parent payment instructions saved.")
        return redirect("billing:cycle_list")

    current_month = timezone.localdate().strftime("%Y-%m")
    month_filter = request.GET.get("month", current_month).strip()
    try:
        selected_month = datetime.strptime(month_filter, "%Y-%m").date()
    except ValueError:
        month_filter = current_month
        selected_month = timezone.localdate().replace(day=1)

    # Build the monthly set first; summary totals are not affected by table filters.
    month_cycles = BillingCycle.objects.filter(
        start_date__year=selected_month.year,
        start_date__month=selected_month.month,
        academic_mapping__is_active=True,
        academic_mapping__student__is_active=True,
    ).select_related(
        "academic_mapping__student",
        "academic_mapping__subject",
        "academic_mapping__teacher__user",
        "statement__payment",
    )

    totals = month_cycles.aggregate(
        billed=Sum("statement__net_payable"),
        collected=Sum(
            "statement__net_payable",
            filter=Q(statement__payment__status=FeePaymentStatus.PAID),
        ),
        review_count=Count(
            "id",
            filter=Q(statement__status=FeeStatementStatus.DRAFT),
        ),
        cycle_count=Count("id"),
    )
    billed_total = totals["billed"] or Decimal("0.00")
    collected_total = totals["collected"] or Decimal("0.00")
    outstanding_total = max(Decimal("0.00"), billed_total - collected_total)

    search_query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip().upper()
    cycles = month_cycles
    if search_query:
        cycles = cycles.filter(
            Q(academic_mapping__student__first_name__icontains=search_query)
            | Q(academic_mapping__student__last_name__icontains=search_query)
            | Q(academic_mapping__student__student_code__icontains=search_query)
            | Q(academic_mapping__subject__subject_name__icontains=search_query)
        )

    status_filters = {
        "DRAFT": Q(statement__status=FeeStatementStatus.DRAFT),
        "APPROVED": Q(statement__status=FeeStatementStatus.APPROVED),
        "SHARED": Q(statement__status=FeeStatementStatus.NOTIFIED),
        "PAID": Q(statement__payment__status=FeePaymentStatus.PAID),
        "UNPAID": (
            Q(statement__status__in=[FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED])
            & (Q(statement__payment__isnull=True) | ~Q(statement__payment__status=FeePaymentStatus.PAID))
            & Q(statement__net_payable__gt=0)
        ),
        "PAYMENT_REVIEW": Q(statement__payment__status=FeePaymentStatus.RECEIPT_SUBMITTED),
    }
    if status_filter in status_filters:
        cycles = cycles.filter(status_filters[status_filter])

    cycles = cycles.order_by(
        "academic_mapping__student__first_name",
        "academic_mapping__student__last_name",
        "academic_mapping__subject__subject_name",
    )

    from calendar import monthrange
    from datetime import date
    month_end = date(
        selected_month.year,
        selected_month.month,
        monthrange(selected_month.year, selected_month.month)[1],
    )
    existing_mapping_ids = set(month_cycles.values_list("academic_mapping_id", flat=True))
    pending_mappings = StudentSubjectTeacher.objects.filter(
        is_active=True,
        student__is_active=True,
    ).exclude(pk__in=existing_mapping_ids).select_related(
        "student", "subject", "teacher__user"
    )
    if search_query:
        pending_mappings = pending_mappings.filter(
            Q(student__first_name__icontains=search_query)
            | Q(student__last_name__icontains=search_query)
            | Q(student__student_code__icontains=search_query)
            | Q(subject__subject_name__icontains=search_query)
        )
    pending_mappings = pending_mappings.order_by(
        "student__first_name", "student__last_name", "subject__subject_name"
    )
    if status_filter:
        pending_mappings = pending_mappings.none()

    children = Student.objects.filter(
        is_active=True,
        academic_mappings__is_active=True,
    ).distinct().order_by("first_name", "last_name")

    context = {
        "children": children,
        "cycles": cycles,
        "pending_mappings": pending_mappings,
        "month_end": month_end,
        "month_filter": month_filter,
        "month_label": selected_month.strftime("%B %Y"),
        "search_query": search_query,
        "status_filter": status_filter,
        "billed_total": billed_total,
        "collected_total": collected_total,
        "outstanding_total": outstanding_total,
        "review_count": totals["review_count"] or 0,
        "cycle_count": totals["cycle_count"] or 0,
        "instructions": instructions,
    }
    return render(request, "admin_portal/billing/cycle_list.html", context)


@role_required("ADMIN")
def mapping_fee_form(request, mapping_pk):
    mapping = get_object_or_404(
        StudentSubjectTeacher.objects.select_related("student", "subject", "teacher__user"),
        pk=mapping_pk, is_active=True,
    )
    if request.method == "POST":
        request.POST = request.POST.copy()
        request.POST["academic_mapping"] = str(mapping.pk)
        return create_billing_cycle(request)
    cycles = mapping.billing_cycles.select_related("statement").order_by("start_date")
    return render(request, "admin_portal/billing/mapping_fee_form.html", {
        "mapping": mapping,
        "cycles": cycles,
        "advance_balance": AdvanceLedger.get_balance(mapping),
    })


@role_required("ADMIN")
@require_POST
def create_billing_cycle(request):
    mapping_id = request.POST.get("academic_mapping")
    month_value = request.POST.get("month", "").strip()
    start_date = parse_date(request.POST.get("start_date", ""))
    end_date = parse_date(request.POST.get("end_date", ""))

    if month_value:
        try:
            from datetime import date, timedelta
            month_start = date.fromisoformat(f"{month_value}-01")
            if month_start.month == 12:
                next_month = month_start.replace(year=month_start.year + 1, month=1)
            else:
                next_month = month_start.replace(month=month_start.month + 1)
            start_date = month_start
            end_date = next_month - timedelta(days=1)
        except ValueError:
            start_date = None
            end_date = None
    notification_date_value = request.POST.get("notification_date")
    notification_date = (
        parse_date(notification_date_value)
        if notification_date_value
        else None
    )
    notification_time_value = request.POST.get("notification_time") or None
    notification_time = parse_time(notification_time_value) if notification_time_value else None
    if notification_time_value and notification_time is None:
        messages.error(request, "Select a valid sharing time.")
        return redirect("billing:cycle_list")

    mapping = get_object_or_404(
        StudentSubjectTeacher,
        pk=mapping_id,
        is_active=True,
    )

    if not start_date or not end_date:
        messages.error(request, "Please select valid cycle dates.")
        return redirect("billing:subject_account", mapping_pk=mapping.pk)

    if end_date < start_date:
        messages.error(
            request,
            "Cycle end date cannot be before the start date.",
        )
        return redirect("billing:subject_account", mapping_pk=mapping.pk)

    if not notification_date:
        messages.error(request, "Select the date when the parent should receive this statement.")
        return redirect("billing:subject_account", mapping_pk=mapping.pk)

    if notification_date < end_date:
        messages.error(
            request,
            "Notification date cannot be before the cycle ends.",
        )
        return redirect("billing:subject_account", mapping_pk=mapping.pk)

    try:
        with transaction.atomic():
            cycle = BillingCycle(
                academic_mapping=mapping,
                start_date=start_date,
                end_date=end_date,
                notification_date=notification_date,
                notification_time=notification_time,
                parent_message=request.POST.get("parent_message", "").strip(),
                created_by=request.user,
            )
            cycle.full_clean()
            cycle.save()

        messages.success(request, "Billing cycle created successfully.")
        return redirect("billing:cycle_detail", pk=cycle.pk)

    except IntegrityError:
        messages.error(
            request,
            "A billing cycle with this assignment and date range already exists.",
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))

    return redirect("billing:subject_account", mapping_pk=mapping.pk)


@role_required("ADMIN")
def billing_cycle_detail(request, pk):
    cycle = get_object_or_404(
        BillingCycle.objects.select_related(
            "academic_mapping__student",
            "academic_mapping__subject",
            "academic_mapping__teacher__user",
        ),
        pk=pk,
    )

    statement = getattr(cycle, "statement", None)
    mapping = cycle.academic_mapping


    if request.method == "POST":
        if not statement:
            messages.error(
                request,
                "Generate the statement before editing its amounts.",
            )
            return redirect("billing:cycle_detail", pk=cycle.pk)

        payment_is_paid = (
            getattr(statement, "payment", None) is not None
            and statement.payment.status == FeePaymentStatus.PAID
        ) or statement.gateway_transactions.filter(
            status=PaymentTransactionStatus.COMPLETED
        ).exists()
        approved_edit_requested = request.POST.get("edit_approved") == "1"

        if statement.status != FeeStatementStatus.DRAFT and not (
            approved_edit_requested
            and statement.status in (FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED)
            and not payment_is_paid
        ):
            messages.error(
                request,
                "This bill is locked. Only an unpaid approved bill can be explicitly unlocked for correction.",
            )
            return redirect("billing:cycle_detail", pk=cycle.pk)

        if payment_is_paid:
            messages.error(request, "A paid bill cannot be edited.")
            return redirect("billing:cycle_detail", pk=cycle.pk)

        try:
            gross = Decimal(request.POST.get("gross_amount", str(statement.gross_amount)) or "0")
            payable = Decimal(request.POST.get("net_payable", str(statement.net_payable)) or "0")
            if gross < 0 or payable < 0:
                raise ValueError("Compensation and payable amounts cannot be negative.")

            notification_date = parse_date(request.POST.get("notification_date", ""))
            notification_time = parse_time(request.POST.get("notification_time", "")) if request.POST.get("notification_time") else None
            if not notification_date:
                raise ValueError("Select the date when the parent should receive this statement.")
            if notification_date < cycle.end_date:
                raise ValueError("The sharing date cannot be before the billing period ends.")

            statement.gross_amount = gross
            statement.cancellation_deduction = Decimal("0.00")
            advance = Decimal(request.POST.get("advance_applied", str(statement.advance_applied)) or "0")
            if advance < 0 or advance > gross:
                raise ValueError("Applied advance must be between zero and the compensation amount.")
            current_available_advance = available_advance(
                mapping, exclude_statement_id=statement.pk
            )
            if advance > current_available_advance:
                raise ValueError(
                    f"Applied advance cannot exceed the available balance of ₹{current_available_advance}."
                )
            statement.advance_applied = advance
            statement.net_payable = payable
            statement.admin_remarks = request.POST.get("admin_remarks", "").strip()
            statement.full_clean()
            if approved_edit_requested:
                # Any correction to an approved/shared bill returns it to draft
                # so the revised amount must be approved again before sharing.
                statement.status = FeeStatementStatus.DRAFT
                statement.approved_by = None
                statement.approved_at = None
                statement.notified_at = None
            statement.save()

            cycle.notification_date = notification_date
            if approved_edit_requested:
                cycle.status = BillingCycleStatus.GENERATED
            cycle.notification_time = notification_time
            cycle.parent_message = request.POST.get("parent_message", "").strip()
            cycle.full_clean()
            cycle.save(update_fields=[
                "notification_date", "notification_time",
                "parent_message", "status", "updated_at",
            ])
            messages.success(request, "Monthly fee statement updated.")

        except (InvalidOperation, ValueError) as exc:
            messages.error(request, str(exc) or "Enter valid fee amounts and sharing date.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))

        return redirect("billing:cycle_detail", pk=cycle.pk)

    session_items = (
        statement.session_items.select_related("session").order_by(
            "session__scheduled_date", "session__start_time"
        ) if statement else []
    )
    present_count = sum(1 for item in session_items if item.line_type == FeeLineType.CHARGE)
    absent_count = len(session_items) - present_count
    attendance_snapshot_total = sum((item.amount for item in session_items), Decimal("0.00"))

    now = timezone.localtime()
    is_due_to_parent = bool(
        statement
        and (
            statement.status == FeeStatementStatus.NOTIFIED
            or (
                statement.status == FeeStatementStatus.APPROVED
                and cycle.notification_date
                and (
                    cycle.notification_date < now.date()
                    or (
                        cycle.notification_date == now.date()
                        and (
                            cycle.notification_time is None
                            or cycle.notification_time <= now.time()
                        )
                    )
                )
            )
        )
    )

    context = {
        "cycle": cycle,
        "is_due_to_parent": is_due_to_parent,
        "payment": getattr(statement, "payment", None) if statement else None,
        "gateway_transactions": statement.gateway_transactions.select_related("receipt").all() if statement else [],
        "statement": statement,
        "session_items": session_items,
        "present_count": present_count,
        "absent_count": absent_count,
        "attendance_snapshot_total": attendance_snapshot_total,
        "can_edit": (
            statement is not None
            and statement.status == FeeStatementStatus.DRAFT
        ),
        "can_unlock_edit": (
            statement is not None
            and statement.status in (FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED)
            and not (
                (getattr(statement, "payment", None) is not None
                 and statement.payment.status == FeePaymentStatus.PAID)
                or statement.gateway_transactions.filter(
                    status=PaymentTransactionStatus.COMPLETED
                ).exists()
            )
        ),
        "is_paid": (
            statement is not None
            and (
                (getattr(statement, "payment", None) is not None
                 and statement.payment.status == FeePaymentStatus.PAID)
                or statement.gateway_transactions.filter(
                    status=PaymentTransactionStatus.COMPLETED
                ).exists()
            )
        ),
        "edit_mode": (
            statement is not None
            and (
                statement.status == FeeStatementStatus.DRAFT
                or (request.GET.get("edit") == "1" and statement.status in (
                    FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED
                ))
            )
        ),
        "can_generate": (
            cycle.status in (
                BillingCycleStatus.OPEN,
                BillingCycleStatus.GENERATED,
            )
            and (
                statement is None
                or statement.status == FeeStatementStatus.DRAFT
            )
        ),
        "can_approve": (
            statement is not None
            and statement.status == FeeStatementStatus.DRAFT
            and cycle.status == BillingCycleStatus.GENERATED
        ),
        "charge_count": (
            statement.session_items.filter(line_type=FeeLineType.CHARGE).count()
            if statement else 0
        ),
        "available_advance": AdvanceLedger.get_balance(mapping),
        "enrollment_advance": mapping.enrollment_advance_amount,

    }

    return render(
        request,
        "admin_portal/billing/cycle_detail.html",
        context,
    )


@role_required("ADMIN")
@require_POST
def generate_statement_view(request, pk):
    cycle = get_object_or_404(BillingCycle, pk=pk)

    try:
        statement = generate_fee_statement(cycle)
        messages.success(
            request,
            "Fee statement generated. Review it before approval.",
        )
        return redirect(
            "billing:cycle_detail",
            pk=statement.billing_cycle_id,
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))

    return redirect("billing:cycle_detail", pk=cycle.pk)


@role_required("ADMIN")
@require_POST
def approve_statement_view(request, pk):
    statement = get_object_or_404(
        FeeStatement.objects.select_related("billing_cycle"),
        pk=pk,
    )

    try:
        approve_fee_statement(statement, request.user)
        messages.success(
            request,
            "Fee statement approved. It will appear in the parent's Fee tab on the selected date and time.",
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))

    return redirect(
        "billing:cycle_detail",
        pk=statement.billing_cycle_id,
    )


@role_required("ADMIN")
@require_POST
def verify_fee_payment(request, pk):
    payment = get_object_or_404(
        FeePayment.objects.select_related("statement__billing_cycle"), pk=pk
    )
    action = request.POST.get("action")
    if action == "approve":
        payment.status = FeePaymentStatus.PAID
        payment.verified_by = request.user
        payment.verified_at = timezone.now()
        payment.admin_note = request.POST.get("admin_note", "").strip()
        payment.save()
        messages.success(request, "Payment confirmed successfully.")
    elif action == "reject":
        payment.status = FeePaymentStatus.REJECTED
        payment.verified_by = request.user
        payment.verified_at = timezone.now()
        payment.admin_note = request.POST.get("admin_note", "").strip()
        payment.save()
        messages.warning(request, "Receipt rejected. Parent can upload a new receipt.")
    return redirect("billing:cycle_detail", pk=payment.statement.billing_cycle_id)


@login_required
def parent_fee_tab(request):
    from apps.students.models import Student
    student_id = request.GET.get("student")
    students = Student.objects.filter(parent=request.user, is_active=True)
    if student_id:
        student = get_object_or_404(students, pk=student_id)
        request.session["parent_selected_student_id"] = student.pk
    else:
        remembered_id = request.session.get("parent_selected_student_id")
        student = students.filter(pk=remembered_id).first() if remembered_id else None
        student = student or students.first()
        if student:
            request.session["parent_selected_student_id"] = student.pk
    if not student:
        return render(request, "parent_portal/fees.html", {"bills": [], "selected_student": None})
    from apps.accounts.models import ParentConsent
    if not ParentConsent.objects.filter(parent=request.user, student=student, privacy_notice_version="1.0", consent_granted=True, withdrawn_at__isnull=True).exists():
        return redirect("accounts:parent_consent", student_id=student.pk)
    now = timezone.localtime()
    due_to_parent = (
        Q(status=FeeStatementStatus.NOTIFIED)
        | (
            Q(status=FeeStatementStatus.APPROVED)
            & (
                Q(billing_cycle__notification_date__lt=now.date())
                | (
                    Q(billing_cycle__notification_date=now.date())
                    & (
                        Q(billing_cycle__notification_time__isnull=True)
                        | Q(billing_cycle__notification_time__lte=now.time())
                    )
                )
            )
        )
    )
    bills = list(FeeStatement.objects.select_related(
        "billing_cycle__academic_mapping__subject",
        "billing_cycle__academic_mapping__teacher__user",
    ).prefetch_related("gateway_transactions__receipt").filter(
        billing_cycle__academic_mapping__student=student,
    ).filter(due_to_parent).order_by("-billing_cycle__notification_date", "-created_at"))

    # If a parent returns using the browser Back button, reconcile the latest
    # open PhonePe order with PhonePe before rendering the available actions.
    # Do not locally mark a payment failed/expired: only PhonePe can confirm it.
    from apps.billing.services.phonepe_service import (
        PhonePeError, refresh_transaction_status,
    )
    for bill in bills:
        latest_txn = bill.gateway_transactions.order_by("-initiated_at").first()
        if (
            latest_txn
            and latest_txn.status in (
                PaymentTransactionStatus.INITIATED,
                PaymentTransactionStatus.PENDING,
            )
            and (timezone.now() - latest_txn.initiated_at).total_seconds() >= 30
        ):
            try:
                refresh_transaction_status(latest_txn)
            except PhonePeError:
                # Preserve the last known state if PhonePe is temporarily unavailable.
                pass

    # Expose the same recorded classroom in/out timestamps to parents
    # that Admin sees in the fee statement attendance breakdown.
    for bill in bills:
        bill.attendance_rows = bill.session_items.filter(
            line_type=FeeLineType.CHARGE
        ).select_related("session").order_by(
            "session__scheduled_date", "session__start_time"
        )

    return render(request, "parent_portal/fees.html", {
        "bills": bills, "selected_student": student,
        "payment_instructions": PaymentInstructions.get_solo(),
        "children": students,
    })


@login_required
@require_POST
def parent_submit_fee_receipt(request, pk):
    now = timezone.localtime()
    due_to_parent = (
        Q(status=FeeStatementStatus.NOTIFIED)
        | (
            Q(status=FeeStatementStatus.APPROVED)
            & (
                Q(billing_cycle__notification_date__lt=now.date())
                | (
                    Q(billing_cycle__notification_date=now.date())
                    & (
                        Q(billing_cycle__notification_time__isnull=True)
                        | Q(billing_cycle__notification_time__lte=now.time())
                    )
                )
            )
        )
    )
    statement = get_object_or_404(
        FeeStatement.objects.select_related("billing_cycle__academic_mapping__student"),
        Q(pk=pk) & due_to_parent,
        billing_cycle__academic_mapping__student__parent=request.user,
    )
    if statement.gateway_transactions.filter(
        status__in=(PaymentTransactionStatus.INITIATED, PaymentTransactionStatus.PENDING, PaymentTransactionStatus.COMPLETED)
    ).exists():
        messages.error(request, "A PhonePe payment is already processing or completed for this statement. Check its status before submitting another payment proof.")
        return redirect("billing:parent_fees")
    existing_payment = getattr(statement, "payment", None)
    if existing_payment and existing_payment.status == FeePaymentStatus.PAID:
        messages.success(request, "This statement is already paid.")
        return redirect("billing:parent_fees")
    receipt = request.FILES.get("receipt")
    if not receipt:
        messages.error(request, "Please attach your payment receipt.")
        return redirect("billing:parent_fees")
    import os
    if os.path.splitext(receipt.name)[1].lower() not in {".jpg", ".jpeg", ".png", ".pdf"}:
        messages.error(request, "Upload a JPG, PNG or PDF receipt.")
        return redirect("billing:parent_fees")
    if receipt.size > 5 * 1024 * 1024:
        messages.error(request, "Receipt must be 5 MB or smaller.")
        return redirect("billing:parent_fees")
    payment, _ = FeePayment.objects.get_or_create(statement=statement)
    payment.receipt = receipt
    payment.transaction_reference = request.POST.get("transaction_reference", "").strip()
    payment.parent_note = request.POST.get("parent_note", "").strip()
    payment.status = FeePaymentStatus.RECEIPT_SUBMITTED
    payment.verified_by = None
    payment.verified_at = None
    payment.save()
    messages.success(request, "Receipt submitted. Admin will verify your payment.")
    return redirect("billing:parent_fees")


@login_required
def view_fee_receipt(request, pk):
    payment = get_object_or_404(
        FeePayment.objects.select_related(
            "statement__billing_cycle__academic_mapping__student"
        ), pk=pk
    )
    student = payment.statement.billing_cycle.academic_mapping.student
    is_admin = getattr(request.user, "role", "") == "ADMIN"
    if not is_admin and student.parent_id != request.user.pk:
        raise Http404
    if not payment.receipt:
        raise Http404
    import os
    response = FileResponse(
        payment.receipt.open("rb"),
        as_attachment=False,
        filename=os.path.basename(payment.receipt.name),
    )
    # This authenticated receipt is intentionally displayed inside the
    # same-origin Admin fee modal. Do not allow embedding by other sites.
    response["X-Frame-Options"] = "SAMEORIGIN"
    return response


@login_required
@require_POST
def parent_start_phonepe_payment(request, pk):
    """Start PhonePe checkout for an approved, shared monthly statement."""
    now = timezone.localtime()
    due_to_parent = (
        Q(status=FeeStatementStatus.NOTIFIED)
        | (
            Q(status=FeeStatementStatus.APPROVED)
            & (
                Q(billing_cycle__notification_date__lt=now.date())
                | (
                    Q(billing_cycle__notification_date=now.date())
                    & (
                        Q(billing_cycle__notification_time__isnull=True)
                        | Q(billing_cycle__notification_time__lte=now.time())
                    )
                )
            )
        )
    )
    statement = get_object_or_404(
        FeeStatement.objects.select_related(
            "billing_cycle__academic_mapping__student"
        ),
        Q(pk=pk) & due_to_parent,
        billing_cycle__academic_mapping__student__parent=request.user,
    )
    from apps.billing.services.phonepe_service import (
        PhonePeError, initiate_statement_payment,
    )
    callback = request.build_absolute_uri(reverse("billing:phonepe_return"))
    redirect_url = f"{callback}?{urlencode({'merchantOrderId': 'PLACEHOLDER'})}"
    try:
        payment_txn, checkout_url = initiate_statement_payment(
            statement, request.user, redirect_url
        )
        return redirect(checkout_url)
    except (ValidationError, PhonePeError) as exc:
        detail = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
        messages.error(request, detail)
        return redirect("billing:parent_fees")


@login_required
def phonepe_return(request):
    merchant_order_id = request.GET.get("merchantOrderId", "").strip()
    payment_txn = get_object_or_404(
        PaymentTransaction.objects.select_related(
            "statement__billing_cycle__academic_mapping__student"
        ),
        merchant_order_id=merchant_order_id,
        statement__billing_cycle__academic_mapping__student__parent=request.user,
    )
    from apps.billing.services.phonepe_service import PhonePeError, refresh_transaction_status
    try:
        refresh_transaction_status(payment_txn)
    except PhonePeError as exc:
        messages.warning(request, f"We could not confirm the payment yet: {exc} Check your fee page again shortly.")
        return redirect("billing:parent_fees")
    # Payment state is displayed on the fee statement card. Avoid duplicating
    # the same status in the global Django messages banner.
    return redirect("billing:parent_fees")


@csrf_exempt
@require_POST
def phonepe_webhook(request):
    """PhonePe SHA-authenticated S2S webhook; status is confirmed via status API."""
    from apps.billing.services.phonepe_service import (
        PhonePeError, refresh_transaction_status, validate_sha_webhook,
    )
    if not validate_sha_webhook(request.headers.get("Authorization", "")):
        return JsonResponse({"status": "UNAUTHORIZED"}, status=401)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return HttpResponseBadRequest("Invalid JSON payload")
    body = payload.get("payload") or {}
    merchant_order_id = body.get("merchantOrderId") or payload.get("merchantOrderId")
    if not merchant_order_id:
        return HttpResponseBadRequest("Missing merchantOrderId")
    payment_txn = PaymentTransaction.objects.filter(merchant_order_id=merchant_order_id).first()
    if not payment_txn:
        return JsonResponse({"status": "ORDER_NOT_FOUND"}, status=404)
    try:
        refresh_transaction_status(payment_txn)
    except PhonePeError:
        # Return a retryable server error so PhonePe can retry delivery.
        return JsonResponse({"status": "RETRY"}, status=503)
    return JsonResponse({"status": "ACKNOWLEDGED"})


@login_required
def generated_fee_receipt(request, pk):
    receipt = get_object_or_404(
        FeeReceipt.objects.select_related("student", "parent", "payment_transaction")
        .prefetch_related("details__statement__billing_cycle__academic_mapping__subject"),
        pk=pk,
    )
    is_admin = getattr(request.user, "role", "") == "ADMIN"
    if not is_admin and receipt.parent_id != request.user.pk:
        raise Http404
    response = render(request, "billing/fee_receipt.html", {"receipt": receipt})
    # Permit the receipt to render in the same-origin Admin modal iframe only.
    response["X-Frame-Options"] = "SAMEORIGIN"
    return response


@login_required
@require_POST
def parent_refresh_phonepe_payment(request, pk):
    payment_txn = get_object_or_404(
        PaymentTransaction.objects.select_related(
            "statement__billing_cycle__academic_mapping__student"
        ),
        pk=pk,
        statement__billing_cycle__academic_mapping__student__parent=request.user,
    )
    from apps.billing.services.phonepe_service import PhonePeError, refresh_transaction_status
    try:
        refresh_transaction_status(payment_txn)
    except PhonePeError as exc:
        messages.warning(request, f"PhonePe status could not be refreshed: {exc}")
        return redirect("billing:parent_fees")
    # The fee statement card renders the refreshed transaction status.
    return redirect("billing:parent_fees")


@role_required("ADMIN")
def fee_student_list(request):
    """Child-first fee workspace landing page."""
    q = request.GET.get("q", "").strip()
    students = Student.objects.filter(
        is_active=True, academic_mappings__is_active=True
    ).annotate(subject_count=Count("academic_mappings", filter=Q(academic_mappings__is_active=True))).distinct()
    if q:
        students = students.filter(
            Q(first_name__icontains=q) | Q(last_name__icontains=q)
            | Q(student_code__icontains=q)
        )
    return render(request, "admin_portal/billing/student_list.html", {
        "students": students.order_by("first_name", "last_name"), "q": q,
    })


@role_required("ADMIN")
def fee_student_detail(request, student_pk):
    """Show the selected child's subject-wise fee accounts."""
    student = get_object_or_404(Student, pk=student_pk, is_active=True)
    mappings = StudentSubjectTeacher.objects.filter(
        student=student, is_active=True
    ).select_related("subject", "teacher__user").prefetch_related("billing_cycles__statement")
    cards = []
    for mapping in mappings:
        cycles = mapping.billing_cycles.select_related("statement").order_by("-start_date")
        statements = [getattr(c, "statement", None) for c in cycles]
        paid_total = Decimal("0.00")
        outstanding = Decimal("0.00")
        for statement in statements:
            if not statement:
                continue
            payment = getattr(statement, "payment", None)
            paid = bool(payment and payment.status == FeePaymentStatus.PAID) or statement.gateway_transactions.filter(status=PaymentTransactionStatus.COMPLETED).exists()
            if paid:
                paid_total += statement.net_payable
            else:
                outstanding += statement.net_payable
        cards.append({
            "mapping": mapping, "cycles": cycles,
            "advance_balance": AdvanceLedger.get_balance(mapping),
            "paid_total": paid_total, "outstanding": outstanding,
        })
    return render(request, "admin_portal/billing/student_detail.html", {
        "student": student, "subject_accounts": cards,
    })


@role_required("ADMIN")
def fee_subject_account(request, mapping_pk):
    """Monthly fee account for one child-subject-teacher assignment."""
    mapping = get_object_or_404(
        StudentSubjectTeacher.objects.select_related("student", "subject", "teacher__user"),
        pk=mapping_pk, is_active=True,
    )
    cycles = list(mapping.billing_cycles.select_related("statement").order_by("-start_date"))
    for cycle in cycles:
        statement = getattr(cycle, "statement", None)
        cycle.present_count = statement.session_items.filter(line_type=FeeLineType.CHARGE).count() if statement else 0
        payment = getattr(statement, "payment", None) if statement else None
        cycle.is_paid = bool(payment and payment.status == FeePaymentStatus.PAID) or bool(statement and statement.gateway_transactions.filter(status=PaymentTransactionStatus.COMPLETED).exists())
        cycle.receipt_submitted = bool(payment and payment.status == FeePaymentStatus.RECEIPT_SUBMITTED)
    ledger = mapping.advance_entries.select_related("statement", "created_by").order_by("-transaction_date", "-created_at")
    from django.db.models import Sum
    ledger_totals = mapping.advance_entries.values("entry_type").annotate(total=Sum("amount"))
    credits = sum((x["total"] for x in ledger_totals if x["entry_type"] == "CREDIT"), Decimal("0.00"))
    debits = sum((x["total"] for x in ledger_totals if x["entry_type"] == "DEBIT"), Decimal("0.00"))
    return render(request, "admin_portal/billing/subject_account.html", {
        "mapping": mapping, "cycles": cycles, "ledger": ledger,
        "advance_balance": AdvanceLedger.get_balance(mapping),
        "advance_credits": credits, "advance_debits": debits,
    })
