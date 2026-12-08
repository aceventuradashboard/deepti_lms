
from datetime import datetime
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from apps.accounts.permissions import AdminRequiredMixin
from apps.students.models import Student, StudentSubjectTeacher
from apps.students.forms import (
    StudentForm,
    StudentSubjectTeacherFormSet,
)
from apps.scheduling.models import (
    Timetable,
    TimetableSlot,
    ClassSession,
    ClassSessionStatus,
)
from apps.attendance.models import AttendanceStatus
from apps.billing.models import (
    AdvanceLedger,
    LedgerEntryType,
    LedgerSource,
    FeeStatementStatus,
    FeePaymentStatus,
)



def save_academic_mappings(formset, user):
    """
    Save course assignments, date-based sessions and advance ledger entries.

    Must be called inside transaction.atomic().
    """

    formset.save(commit=False)

    for obj in formset.deleted_objects:
        # Keep academic and attendance history. If sessions exist, archive the
        # mapping instead of cascading a destructive delete.
        has_sessions = ClassSession.objects.filter(
            timetable_slot__timetable__academic_mapping=obj
        ).exists()
        if has_sessions:
            obj.is_active = False
            obj.save(update_fields=["is_active", "updated_at"])
            Timetable.objects.filter(academic_mapping=obj).update(
                is_active=False, updated_at=timezone.now()
            )
            ClassSession.objects.filter(
                timetable_slot__timetable__academic_mapping=obj,
                status=ClassSessionStatus.SCHEDULED,
                scheduled_date__gte=timezone.localdate(),
            ).update(
                status=ClassSessionStatus.CANCELLED,
                cancellation_reason="Course assignment archived by administrator.",
                cancelled_at=timezone.now(),
                updated_at=timezone.now(),
            )
        else:
            obj.delete()

    for form in formset.forms:

        if not hasattr(form, "cleaned_data"):
            continue

        if not form.cleaned_data:
            continue

        if form.cleaned_data.get("DELETE"):
            continue

        if not form.has_changed():
            continue

        old_advance = Decimal("0.00")

        if form.instance.pk:
            old_advance = (
                StudentSubjectTeacher.objects.filter(
                    pk=form.instance.pk
                ).values_list(
                    "enrollment_advance_amount",
                    flat=True
                ).first()
                or Decimal("0.00")
            )

        mapping = form.save(commit=False)
        mapping.student = formset.instance
        mapping.save()

        new_advance = (
            mapping.enrollment_advance_amount or Decimal("0.00")
        )

        # Check whether this mapping already has ledger history.
        has_ledger_history = AdvanceLedger.objects.filter(
            academic_mapping=mapping
        ).exists()

        if not has_ledger_history and new_advance > Decimal("0.00"):

            # Initialize the ledger for an existing enrollment
            # whose advance was saved before ledger integration.
            AdvanceLedger.objects.create(
                academic_mapping=mapping,
                entry_type=LedgerEntryType.CREDIT,
                source=LedgerSource.ENROLLMENT_ADVANCE,
                amount=new_advance,
                transaction_date=timezone.localdate(),
                notes="Initial enrollment advance recorded in ledger.",
                created_by=user,
            )

        elif has_ledger_history:

            advance_difference = new_advance - old_advance

            if advance_difference > Decimal("0.00"):

                AdvanceLedger.objects.create(
                    academic_mapping=mapping,
                    entry_type=LedgerEntryType.CREDIT,
                    source=LedgerSource.ADJUSTMENT,
                    amount=advance_difference,
                    transaction_date=timezone.localdate(),
                    notes="Additional enrollment advance adjustment.",
                    created_by=user,
                )

            elif advance_difference < Decimal("0.00"):

                amount_to_reverse = abs(advance_difference)

                available_balance = AdvanceLedger.get_balance(mapping)

                if amount_to_reverse > available_balance:
                    raise ValidationError(
                        f"Advance for {mapping.subject} cannot be reduced. "
                        f"Available course advance is ₹{available_balance}."
                    )

                AdvanceLedger.objects.create(
                    academic_mapping=mapping,
                    entry_type=LedgerEntryType.DEBIT,
                    source=LedgerSource.ADJUSTMENT,
                    amount=amount_to_reverse,
                    transaction_date=timezone.localdate(),
                    notes="Adjustment to enrollment advance amount.",
                    created_by=user,
                )

        save_timetable_for_mapping(
            mapping,
            form.cleaned_data
        )


def save_timetable_for_mapping(mapping, data):
    """
    Add, edit or reschedule individual class sessions without overwriting
    historical records. Existing completed/cancelled sessions are immutable.
    Omitted sessions are never silently cancelled.
    """
    valid_from = data.get("valid_from")
    valid_until = data.get("valid_until")
    sessions_data = data.get("sessions_data") or []

    existing_timetable = Timetable.objects.filter(
        academic_mapping=mapping
    ).first()

    if not valid_from and not valid_until and not sessions_data:
        # Do not deactivate an existing timetable just because the admin has
        # not edited its date fields in this form submission.
        if existing_timetable:
            return
        return

    if not valid_from or not valid_until:
        raise ValueError("Both schedule start and end dates are required.")
    if valid_until < valid_from:
        raise ValueError("Schedule end date cannot be before start date.")
    if not sessions_data:
        raise ValueError("At least one class date must be selected.")

    timetable, _ = Timetable.objects.update_or_create(
        academic_mapping=mapping,
        defaults={
            "timezone": "Asia/Kolkata",
            "valid_from": valid_from,
            "valid_until": valid_until,
            "is_active": True,
        },
    )

    parsed_sessions = []
    seen_dates = set()
    for index, item in enumerate(sessions_data, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Session {index}: invalid schedule data.")
        try:
            session_date = datetime.strptime(item["date"], "%Y-%m-%d").date()
            start_time = datetime.strptime(item["start_time"], "%H:%M").time()
            end_time = datetime.strptime(item["end_time"], "%H:%M").time()
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Session {index}: enter a valid date and time.")
        existing_session = None
        if item.get("id"):
            try:
                existing_session = ClassSession.objects.get(
                    pk=item["id"],
                    timetable_slot__timetable=timetable,
                )
            except ClassSession.DoesNotExist:
                raise ValueError("A selected class session no longer exists. Refresh and try again.")

        is_locked_history = bool(
            existing_session and existing_session.status != ClassSessionStatus.SCHEDULED
        )
        date_is_unchanged = bool(
            existing_session and existing_session.scheduled_date == session_date
        )
        if not is_locked_history and not date_is_unchanged:
            if session_date < valid_from or session_date > valid_until:
                raise ValueError(f"Class date {session_date} is outside the timetable range.")
        if end_time <= start_time:
            raise ValueError(f"End time must be later than start time on {session_date}.")
        if session_date in seen_dates:
            raise ValueError(f"Duplicate class date selected: {session_date}.")
        seen_dates.add(session_date)
        parsed_sessions.append({
            "id": item.get("id"),
            "date": session_date,
            "start_time": start_time,
            "end_time": end_time,
        })

    slots_by_weekday = {}
    for item in parsed_sessions:
        session_date = item["date"]
        weekday = session_date.weekday()
        slot = slots_by_weekday.get(weekday)
        if slot is None:
            slot, _ = TimetableSlot.objects.get_or_create(
                timetable=timetable,
                day_of_week=weekday,
                defaults={
                    "start_time": item["start_time"],
                    "end_time": item["end_time"],
                    "is_active": True,
                },
            )
            if not slot.is_active:
                slot.is_active = True
                slot.save(update_fields=["is_active", "updated_at"])
            slots_by_weekday[weekday] = slot

        duration = datetime.combine(session_date, item["end_time"]) - datetime.combine(
            session_date, item["start_time"]
        )
        duration_minutes = int(duration.total_seconds() // 60)

        if item["id"]:
            try:
                session = ClassSession.objects.select_for_update().get(
                    pk=item["id"],
                    timetable_slot__timetable=timetable,
                )
            except ClassSession.DoesNotExist:
                raise ValueError("A selected class session no longer exists. Refresh and try again.")
            if session.status != ClassSessionStatus.SCHEDULED:
                # Completed/cancelled/missed records remain historical and are
                # never modified by a timetable edit.
                continue
            duplicate = ClassSession.objects.filter(
                timetable_slot__timetable=timetable,
                scheduled_date=session_date,
            ).exclude(pk=session.pk).exists()
            if duplicate:
                raise ValueError(f"A class already exists for {session_date}. Edit that existing class instead.")
            session.timetable_slot = slot
            session.scheduled_date = session_date
            session.start_time = item["start_time"]
            session.end_time = item["end_time"]
            session.duration_minutes = duration_minutes
            session.save(update_fields=[
                "timetable_slot", "scheduled_date", "start_time",
                "end_time", "duration_minutes", "updated_at"
            ])
        else:
            existing = ClassSession.objects.filter(
                timetable_slot__timetable=timetable,
                scheduled_date=session_date,
            ).first()
            if existing:
                # Never create a duplicate or overwrite a historical record.
                if existing.status == ClassSessionStatus.SCHEDULED:
                    existing.start_time = item["start_time"]
                    existing.end_time = item["end_time"]
                    existing.duration_minutes = duration_minutes
                    existing.save(update_fields=[
                        "start_time", "end_time", "duration_minutes", "updated_at"
                    ])
                continue
            ClassSession.objects.create(
                timetable_slot=slot,
                scheduled_date=session_date,
                start_time=item["start_time"],
                end_time=item["end_time"],
                duration_minutes=duration_minutes,
                status=ClassSessionStatus.SCHEDULED,
            )


class StudentListView(AdminRequiredMixin, View):

    template_name = "admin_portal/students/list.html"

    def get(self, request):

        students = Student.objects.select_related(
            "parent"
        ).prefetch_related(
            "academic_mappings__subject",
            "academic_mappings__teacher__user"
        ).all()

        search = request.GET.get("search", "").strip()
        status = request.GET.get("status", "")

        if search:
            students = students.filter(
                Q(student_code__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(parent__first_name__icontains=search) |
                Q(parent__last_name__icontains=search) |
                Q(parent__email__icontains=search)
            )

        if status == "active":
            students = students.filter(is_active=True)

        elif status == "inactive":
            students = students.filter(is_active=False)

        paginator = Paginator(students, 10)
        page_obj = paginator.get_page(request.GET.get("page"))

        context = {
            "students": page_obj,
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "total_students": Student.objects.count(),
            "active_students": Student.objects.filter(
                is_active=True
            ).count(),
            "inactive_students": Student.objects.filter(
                is_active=False
            ).count(),
        }

        return render(request, self.template_name, context)


class StudentCreateView(AdminRequiredMixin, View):

    template_name = "admin_portal/students/form.html"

    def get(self, request):

        form = StudentForm()
        mapping_formset = StudentSubjectTeacherFormSet()

        return render(request, self.template_name, {
            "form": form,
            "mapping_formset": mapping_formset,
            "page_heading": "Add Student",
            "is_create": True,
        })

    def post(self, request):

        form = StudentForm(request.POST)
        mapping_formset = StudentSubjectTeacherFormSet(request.POST)

        # Validate independently. Do not use short-circuit validation.
        form_valid = form.is_valid()
        formset_valid = mapping_formset.is_valid()

        if form_valid and formset_valid:

            try:
                with transaction.atomic():

                    student = form.save()

                    mapping_formset.instance = student

                    save_academic_mappings(
                        mapping_formset,
                        request.user
                    )

                messages.success(
                    request,
                    "Student, academic assignments and timetable saved successfully."
                )

                return redirect("students:student_list")

            except (ValidationError, ValueError) as error:

                print("\n========== STUDENT SAVE ERROR ==========")
                print(error)

                error_messages = (
                    error.messages
                    if isinstance(error, ValidationError)
                    else [str(error)]
                )

                mapping_formset._non_form_errors = (
                    mapping_formset.error_class(error_messages)
                )

        else:

            print("\n========== STUDENT FORM ERRORS ==========")
            print(form.errors)

            print("\n========== MAPPING FORMSET ERRORS ==========")
            print(mapping_formset.errors)

            print("\n========== MAPPING NON-FORM ERRORS ==========")
            print(mapping_formset.non_form_errors())

            for index, mapping_form in enumerate(mapping_formset.forms):
                print(f"\nMapping form {index} errors:")
                print(mapping_form.errors)

        return render(request, self.template_name, {
            "form": form,
            "mapping_formset": mapping_formset,
            "page_heading": "Add Student",
            "is_create": True,
        })


class StudentUpdateView(AdminRequiredMixin, View):

    template_name = "admin_portal/students/form.html"

    def get(self, request, pk):

        student = get_object_or_404(Student, pk=pk)

        form = StudentForm(instance=student)

        mapping_formset = StudentSubjectTeacherFormSet(
            instance=student
        )

        return render(request, self.template_name, {
            "form": form,
            "mapping_formset": mapping_formset,
            "student": student,
            "page_heading": "Edit Student",
            "is_create": False,
        })

    def post(self, request, pk):

        student = get_object_or_404(Student, pk=pk)

        form = StudentForm(
            request.POST,
            instance=student
        )

        mapping_formset = StudentSubjectTeacherFormSet(
            request.POST,
            instance=student
        )

        form_valid = form.is_valid()
        formset_valid = mapping_formset.is_valid()

        if form_valid and formset_valid:

            try:
                with transaction.atomic():

                    form.save()

                    save_academic_mappings(
                        mapping_formset,
                        request.user
                    )

                messages.success(
                    request,
                    "Student, academic assignments and timetable updated successfully."
                )

                return redirect("students:student_list")

            except (ValidationError, ValueError) as error:

                print("\n========== STUDENT UPDATE ERROR ==========")
                print(error)

                error_messages = (
                    error.messages
                    if isinstance(error, ValidationError)
                    else [str(error)]
                )

                mapping_formset._non_form_errors = (
                    mapping_formset.error_class(error_messages)
                )

        else:

            print("\n========== STUDENT UPDATE FORM ERRORS ==========")
            print(form.errors)

            print("\n========== MAPPING FORMSET ERRORS ==========")
            print(mapping_formset.errors)

            print("\n========== MAPPING NON-FORM ERRORS ==========")
            print(mapping_formset.non_form_errors())

            for index, mapping_form in enumerate(mapping_formset.forms):
                print(f"\nMapping form {index} errors:")
                print(mapping_form.errors)

        return render(request, self.template_name, {
            "form": form,
            "mapping_formset": mapping_formset,
            "student": student,
            "page_heading": "Edit Student",
            "is_create": False,
        })


class StudentToggleActiveView(AdminRequiredMixin, View):

    def post(self, request, pk):

        student = get_object_or_404(Student, pk=pk)

        student.is_active = not student.is_active
        student.save()

        status_message = (
            "activated" if student.is_active else "deactivated"
        )

        messages.success(
            request,
            f"Student {status_message} successfully."
        )

        return redirect("students:student_list")


class SubjectTeachersAPIView(AdminRequiredMixin, View):

    def get(self, request):

        from django.http import JsonResponse
        from apps.teachers.models import TeacherSubject

        subject_id = request.GET.get("subject_id")

        if not subject_id:
            return JsonResponse({"teachers": []})

        teachers = TeacherSubject.objects.filter(
            subject_id=subject_id,
            is_active=True,
            teacher__is_active=True,
            teacher__user__is_active=True
        ).select_related(
            "teacher__user"
        ).order_by(
            "teacher__user__first_name"
        )

        data = []

        for mapping in teachers:
            user = mapping.teacher.user

            data.append({
                "id": mapping.teacher_id,
                "name": user.get_full_name() or user.email,
            })

        return JsonResponse({"teachers": data})


class StudentDetailView(AdminRequiredMixin, View):

    template_name = "admin_portal/students/detail.html"

    def get(self, request, pk):

        student = get_object_or_404(
            Student.objects.select_related("parent"),
            pk=pk
        )

        mappings = list(
            student.academic_mappings
            .select_related(
                "subject",
                "teacher__user"
            )
            .prefetch_related(
                "timetable__weekly_slots__sessions__attendance",
                "timetable__weekly_slots__sessions__teacher_remark",
                "timetable__weekly_slots__sessions__uploaded_notes",
                "timetable__weekly_slots__sessions__participant_logs"
            )
            .all()
        )

        sessions = []

        for mapping in mappings:

            timetable = getattr(mapping, "timetable", None)
            mapping.profile_timetable = timetable

            if not timetable:
                continue

            for slot in timetable.weekly_slots.all():

                mapping.profile_slots = getattr(
                    mapping,
                    "profile_slots",
                    []
                )

                mapping.profile_slots.append(slot)

                for session in slot.sessions.all():

                    attendance = getattr(
                        session,
                        "attendance",
                        None
                    )

                    remark = getattr(
                        session,
                        "teacher_remark",
                        None
                    )

                    notes = list(
                        session.uploaded_notes.all()
                    )

                    participant_logs = list(
                        session.participant_logs.all().order_by("joined_at")
                    )
                    teacher_logs = [
                        log for log in participant_logs
                        if log.participant_role == "TEACHER"
                    ]
                    student_logs = [
                        log for log in participant_logs
                        if log.participant_role == "STUDENT"
                    ]

                    def _time_range(logs):
                        if not logs:
                            return {"time_in": None, "time_out": None, "intervals": []}
                        first = logs[0]
                        last = logs[-1]
                        return {
                            "time_in": timezone.localtime(first.joined_at),
                            "time_out": timezone.localtime(last.left_at) if last.left_at else None,
                            "intervals": logs,
                        }

                    sessions.append({
                        "session": session,
                        "mapping": mapping,
                        "attendance": attendance,
                        "remark": remark,
                        "notes": notes,
                        "teacher_timing": _time_range(teacher_logs),
                        "student_timing": _time_range(student_logs),
                    })

        # Chronological history: oldest session first.
        sessions.sort(
            key=lambda item: (
                item["session"].scheduled_date,
                item["session"].start_time
            )
        )

        completed_count = sum(
            1 for item in sessions
            if item["session"].status == "COMPLETED"
        )

        scheduled_count = sum(
            1 for item in sessions
            if item["session"].status == "SCHEDULED"
        )

        cancelled_count = sum(
            1 for item in sessions
            if item["session"].status == "CANCELLED"
        )

        missed_count = sum(
            1 for item in sessions
            if item["session"].status == "MISSED"
        )

        present_count = sum(
            1 for item in sessions
            if item["attendance"]
            and item["attendance"].status == AttendanceStatus.PRESENT
        )

        absent_count = sum(
            1 for item in sessions
            if item["attendance"]
            and item["attendance"].status == AttendanceStatus.ABSENT
        )

        pending_attendance_count = sum(
            1 for item in sessions
            if not item["attendance"]
        )

        # Build course-wise billing summaries from the existing ledger and
        # billing-cycle/statement records. No parallel billing data is created.
        from apps.billing.models import BillingCycle, FeeStatement
        fee_summaries = []
        total_advance_balance = Decimal("0.00")
        total_advance_received = Decimal("0.00")
        total_outstanding = Decimal("0.00")
        for mapping in mappings:
            available_advance = AdvanceLedger.get_balance(mapping)
            ledger_entries = list(mapping.advance_entries.all())
            advance_received = sum(
                (entry.amount for entry in ledger_entries if entry.entry_type == "CREDIT"),
                Decimal("0.00"),
            )
            cycles = list(
                BillingCycle.objects.filter(academic_mapping=mapping)
                .select_related("statement")
                .order_by("start_date")
            )
            cycle_rows = []
            mapping_outstanding = Decimal("0.00")
            for cycle in cycles:
                statement = getattr(cycle, "statement", None)
                payment = getattr(statement, "payment", None) if statement else None
                payment_status = payment.status if payment else "PENDING"
                if statement and statement.net_payable <= 0:
                    payment_status = "COVERED_BY_ADVANCE"
                elif statement and payment_status == FeePaymentStatus.PAID:
                    payment_status = "PAID"
                elif statement and payment_status == FeePaymentStatus.RECEIPT_SUBMITTED:
                    payment_status = "RECEIPT_SUBMITTED"
                elif statement:
                    payment_status = "PENDING"
                if statement and statement.status in (FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED):
                    if payment_status == "PENDING":
                        mapping_outstanding += statement.net_payable
                cycle_rows.append({
                    "cycle": cycle,
                    "statement": statement,
                    "payment": payment,
                    "payment_status": payment_status,
                })
            mapping.available_advance = available_advance
            mapping.advance_received = advance_received
            mapping.billing_cycle_rows = cycle_rows
            mapping.outstanding_amount = mapping_outstanding
            fee_summaries.append(mapping)
            total_advance_balance += available_advance
            total_advance_received += advance_received
            total_outstanding += mapping_outstanding

        context = {
            "student": student,
            "fee_summaries": fee_summaries,
            "total_advance_balance": total_advance_balance,
            "total_advance_received": total_advance_received,
            "total_outstanding": total_outstanding,
            "mappings": mappings,
            "sessions": sessions,

            "total_courses": sum(
                1 for mapping in mappings
                if mapping.is_active
            ),

            "total_sessions": len(sessions),
            "completed_sessions": completed_count,
            "scheduled_sessions": scheduled_count,
            "cancelled_sessions": cancelled_count,
            "missed_sessions": missed_count,

            "present_sessions": present_count,
            "absent_sessions": absent_count,
            "pending_attendance": pending_attendance_count,

            "total_remarks": sum(
                1 for item in sessions
                if item["remark"]
            ),

            "total_uploaded_notes": sum(
                len(item["notes"])
                for item in sessions
            ),
        }

        return render(request, self.template_name, context)
