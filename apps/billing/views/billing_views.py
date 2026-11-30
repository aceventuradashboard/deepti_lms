
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.http import FileResponse, Http404
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required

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
)
from apps.billing.services import (
    generate_fee_statement,
    approve_fee_statement,
)
from apps.students.models import StudentSubjectTeacher


@role_required("ADMIN")
def billing_cycle_list(request):
    instructions = PaymentInstructions.get_solo()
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
    cycles = (
        BillingCycle.objects.select_related(
            "academic_mapping__student",
            "academic_mapping__subject",
            "academic_mapping__teacher__user",
        )
        .order_by("-start_date", "-created_at")
    )
    search = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "")
    if search:
        from django.db.models import Q
        cycles = cycles.filter(
            Q(academic_mapping__student__first_name__icontains=search)
            | Q(academic_mapping__student__last_name__icontains=search)
            | Q(academic_mapping__subject__subject_name__icontains=search)
        )
    if status_filter == "PAID":
        cycles = cycles.filter(statement__payment__status=FeePaymentStatus.PAID)
    elif status_filter == "RECEIPT_SUBMITTED":
        cycles = cycles.filter(statement__payment__status=FeePaymentStatus.RECEIPT_SUBMITTED)
    elif status_filter == "PENDING":
        cycles = cycles.filter(statement__status=FeeStatementStatus.APPROVED).exclude(
            statement__payment__status=FeePaymentStatus.PAID
        ).exclude(statement__payment__status=FeePaymentStatus.RECEIPT_SUBMITTED)

    mappings = (
        StudentSubjectTeacher.objects.filter(is_active=True)
        .select_related("student", "subject", "teacher__user")
        .order_by("student__first_name", "subject__subject_name")
    )

    report_rows = []
    for mapping in mappings:
        latest_cycle = mapping.billing_cycles.select_related("statement__payment").order_by("-created_at").first()
        if search and search.lower() not in str(mapping.student).lower() and search.lower() not in str(mapping.subject).lower():
            continue
        latest_statement = getattr(latest_cycle, "statement", None) if latest_cycle else None
        payment_status = getattr(getattr(latest_statement, "payment", None), "status", "") if latest_statement else ""
        if status_filter == "PAID" and payment_status != FeePaymentStatus.PAID:
            continue
        if status_filter == "RECEIPT_SUBMITTED" and payment_status != FeePaymentStatus.RECEIPT_SUBMITTED:
            continue
        if status_filter == "PENDING" and (not latest_statement or latest_statement.status != FeeStatementStatus.NOTIFIED or payment_status in (FeePaymentStatus.PAID, FeePaymentStatus.RECEIPT_SUBMITTED)):
            continue
        report_rows.append({"mapping": mapping, "cycle": latest_cycle})

    context = {
        "cycles": cycles,
        "report_rows": report_rows,
        "mappings": mappings,
        "search": search,
        "status_filter": status_filter,
        "instructions": instructions,
    }

    return render(
        request,
        "admin_portal/billing/cycle_list.html",
        context,
    )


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
    return render(request, "admin_portal/billing/mapping_fee_form.html", {"mapping": mapping})


@role_required("ADMIN")
@require_POST
def create_billing_cycle(request):
    mapping_id = request.POST.get("academic_mapping")
    start_date = parse_date(request.POST.get("start_date", ""))
    end_date = parse_date(request.POST.get("end_date", ""))
    notification_date_value = request.POST.get("notification_date")
    notification_date = (
        parse_date(notification_date_value)
        if notification_date_value
        else None
    )
    notification_time_value = request.POST.get("notification_time") or None
    from django.utils.dateparse import parse_time
    notification_time = parse_time(notification_time_value) if notification_time_value else None

    mapping = get_object_or_404(
        StudentSubjectTeacher,
        pk=mapping_id,
        is_active=True,
    )

    if not start_date or not end_date:
        messages.error(request, "Please select valid cycle dates.")
        return redirect("billing:cycle_list")

    if end_date < start_date:
        messages.error(
            request,
            "Cycle end date cannot be before the start date.",
        )
        return redirect("billing:cycle_list")

    if notification_date and notification_date < end_date:
        messages.error(
            request,
            "Notification date cannot be before the cycle ends.",
        )
        return redirect("billing:cycle_list")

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

    return redirect("billing:cycle_list")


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

        if statement.status != FeeStatementStatus.DRAFT:
            messages.error(
                request,
                "Only draft statements can be edited.",
            )
            return redirect("billing:cycle_detail", pk=cycle.pk)

        try:
            # Admin may adjust the generated statement amounts for this
            # billing period only. The source attendance/cancellation records
            # and the snapshotted session lines are never modified here.
            gross = Decimal(request.POST.get("gross_amount", str(statement.gross_amount)) or "0")
            cancellation = Decimal(request.POST.get("cancellation_deduction", str(statement.cancellation_deduction)) or "0")
            advance = Decimal(request.POST.get("advance_paid_offline", "0") or "0")
            if min(gross, cancellation, advance) < 0 or cancellation > gross or advance > gross - cancellation:
                raise ValueError

            statement.gross_amount = gross
            statement.cancellation_deduction = cancellation
            statement.advance_applied = advance
            statement.net_payable = gross - cancellation - advance
            statement.admin_remarks = request.POST.get(
                "admin_remarks", ""
            ).strip()
            statement.full_clean()
            statement.save()

            messages.success(request, "Draft statement updated.")

        except (InvalidOperation, ValueError):
            messages.error(
                request,
                "Enter a valid offline advance. It cannot exceed the fee calculated from attendance after cancellation deductions.",
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))

        return redirect("billing:cycle_detail", pk=cycle.pk)

    session_items = (
        statement.session_items.select_related(
            "session",
            "session__cancelled_by",
        ).order_by(
            "session__scheduled_date",
            "session__start_time",
        )
        if statement
        else []
    )

    context = {
        "cycle": cycle,
        "payment": getattr(statement, "payment", None) if statement else None,
        "statement": statement,
        "session_items": session_items,
        "can_edit": (
            statement is not None
            and statement.status == FeeStatementStatus.DRAFT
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
            statement.session_items.filter(
                line_type=FeeLineType.CHARGE
            ).count()
            if statement else 0
        ),
        "cancellation_count": (
            statement.session_items.filter(
                line_type=FeeLineType.TEACHER_CANCELLATION
            ).count()
            if statement else 0
        ),
        "not_charged_count": (
            statement.session_items.filter(
                line_type=FeeLineType.NOT_CHARGED
            ).count()
            if statement else 0
        ),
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
            "Fee statement approved. Click Send to Parent when you are ready to publish it.",
        )
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))

    return redirect(
        "billing:cycle_detail",
        pk=statement.billing_cycle_id,
    )


@role_required("ADMIN")
@require_POST
def send_fee_statement_to_parent(request, pk):
    """Publish an approved fee statement immediately to the parent's Fee tab."""
    with transaction.atomic():
        statement = get_object_or_404(
            FeeStatement.objects.select_for_update().select_related("billing_cycle"),
            pk=pk,
        )
        if statement.status == FeeStatementStatus.NOTIFIED:
            messages.info(request, "This fee statement has already been sent to the parent.")
        elif statement.status != FeeStatementStatus.APPROVED:
            messages.error(request, "Approve the fee statement before sending it to the parent.")
        else:
            statement.status = FeeStatementStatus.NOTIFIED
            statement.notified_at = timezone.now()
            statement.save(update_fields=["status", "notified_at", "updated_at"])
            BillingCycle.objects.filter(pk=statement.billing_cycle_id).update(
                status=BillingCycleStatus.NOTIFIED
            )
            messages.success(request, "Fee statement sent to the parent. It is now available in the Parent Fee tab.")
    return redirect("billing:cycle_detail", pk=statement.billing_cycle_id)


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
    bills = FeeStatement.objects.select_related(
        "billing_cycle__academic_mapping__subject",
        "billing_cycle__academic_mapping__teacher__user",
    ).filter(
        billing_cycle__academic_mapping__student=student,
        status=FeeStatementStatus.NOTIFIED,
    ).order_by("-billing_cycle__notification_date")
    return render(request, "parent_portal/fees.html", {
        "bills": bills, "selected_student": student,
        "payment_instructions": PaymentInstructions.get_solo(),
        "children": students,
    })


@login_required
@require_POST
def parent_submit_fee_receipt(request, pk):
    statement = get_object_or_404(
        FeeStatement.objects.select_related("billing_cycle__academic_mapping__student"),
        pk=pk, status=FeeStatementStatus.NOTIFIED,
        billing_cycle__academic_mapping__student__parent=request.user,
    )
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
    return FileResponse(
        payment.receipt.open("rb"),
        as_attachment=False,
        filename=os.path.basename(payment.receipt.name),
    )
