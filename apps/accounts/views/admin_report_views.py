from datetime import datetime, timedelta
import csv

from django.contrib.auth import get_user_model
from django.shortcuts import render
from django.http import HttpResponse
from django.utils import timezone
from django.views import View
from django.db.models import Q

from apps.accounts.permissions import AdminRequiredMixin
from apps.attendance.models import AttendanceStatus
from apps.scheduling.models import ClassSession, ClassSessionStatus
from apps.teachers.models import Teacher


User = get_user_model()


def _parse_date(value, fallback):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return fallback


def _parse_time(value, fallback):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except (TypeError, ValueError):
        return fallback


def _minutes(value):
    return value.hour * 60 + value.minute


def _clock(minutes):
    return (datetime.min + timedelta(minutes=minutes)).time()


def _free_gaps(window_start, window_end, sessions):
    """Return gaps in the admin-selected planning window not occupied by classes."""
    start = _minutes(window_start)
    end = _minutes(window_end)
    occupied = []

    for session in sessions:
        left = max(start, _minutes(session.start_time))
        right = min(end, _minutes(session.end_time))
        if right > left:
            occupied.append((left, right))

    occupied.sort()
    merged = []
    for left, right in occupied:
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], right))
        else:
            merged.append((left, right))

    gaps = []
    cursor = start
    for left, right in merged:
        if left > cursor:
            gaps.append((_clock(cursor), _clock(left)))
        cursor = max(cursor, right)
    if cursor < end:
        gaps.append((_clock(cursor), _clock(end)))
    return gaps


class AdminTeacherReportView(AdminRequiredMixin, View):
    template_name = "admin_portal/reports/teacher_report.html"

    def get(self, request):
        today = timezone.localdate()
        view_mode = request.GET.get("view", "daily")
        if view_mode not in {"daily", "monthly"}:
            view_mode = "daily"

        selected_date = _parse_date(request.GET.get("date"), today)
        month_value = request.GET.get("month") or today.strftime("%Y-%m")
        try:
            month_start = datetime.strptime(month_value, "%Y-%m").date().replace(day=1)
        except ValueError:
            month_start = today.replace(day=1)
            month_value = month_start.strftime("%Y-%m")

        if month_start.month == 12:
            next_month = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month = month_start.replace(month=month_start.month + 1)
        month_end = next_month - timedelta(days=1)

        window_start = _parse_time(request.GET.get("start_time"), datetime.strptime("09:00", "%H:%M").time())
        window_end = _parse_time(request.GET.get("end_time"), datetime.strptime("21:00", "%H:%M").time())
        if _minutes(window_end) <= _minutes(window_start):
            window_start = datetime.strptime("09:00", "%H:%M").time()
            window_end = datetime.strptime("21:00", "%H:%M").time()

        teachers = Teacher.objects.filter(is_active=True).select_related("user").order_by(
            "user__first_name", "user__last_name"
        )
        selected_teacher_id = request.GET.get("teacher", "").strip()
        if selected_teacher_id.isdigit():
            teachers = teachers.filter(pk=int(selected_teacher_id))

        base_sessions = ClassSession.objects.select_related(
            "timetable_slot__timetable__academic_mapping__student",
            "timetable_slot__timetable__academic_mapping__teacher__user",
            "timetable_slot__timetable__academic_mapping__subject",
        ).prefetch_related("attendance")

        availability_filter = request.GET.get("availability", "all")
        if availability_filter not in {"all", "available", "busy"}:
            availability_filter = "all"

        rows = []
        total_classes = 0
        available_count = 0
        busy_count = 0

        if view_mode == "daily":
            day_sessions = base_sessions.filter(
                scheduled_date=selected_date
            ).exclude(status=ClassSessionStatus.CANCELLED).order_by("start_time")

            for teacher in teachers:
                sessions = [
                    session for session in day_sessions
                    if session.timetable_slot.timetable.academic_mapping.teacher_id == teacher.pk
                ]
                gaps = _free_gaps(window_start, window_end, sessions)
                useful_gaps = [
                    {"start": start, "end": end,
                     "duration": _minutes(end) - _minutes(start)}
                    for start, end in gaps
                    if _minutes(end) - _minutes(start) >= 30
                ]
                is_available = bool(useful_gaps)
                available_count += int(is_available)
                busy_count += int(not is_available)
                total_classes += len(sessions)

                rows.append({
                    "teacher": teacher,
                    "sessions": sessions,
                    "free_gaps": useful_gaps,
                    "class_count": len(sessions),
                    "available": is_available,
                })

            if availability_filter == "available":
                rows = [row for row in rows if row["available"]]
            elif availability_filter == "busy":
                rows = [row for row in rows if not row["available"]]

        else:
            month_sessions = list(
                base_sessions.filter(
                    scheduled_date__range=(month_start, month_end)
                ).exclude(status=ClassSessionStatus.CANCELLED).order_by("scheduled_date", "start_time")
            )
            for teacher in teachers:
                sessions = [
                    session for session in month_sessions
                    if session.timetable_slot.timetable.academic_mapping.teacher_id == teacher.pk
                ]
                present_count = sum(
                    1 for session in sessions
                    if getattr(getattr(session, "attendance", None), "status", None) == AttendanceStatus.PRESENT
                )
                total_classes += len(sessions)
                rows.append({
                    "teacher": teacher,
                    "sessions": sessions,
                    "class_count": len(sessions),
                    "present_count": present_count,
                    "other_count": len(sessions) - present_count,
                })

        context = {
            "view_mode": view_mode,
            "selected_date": selected_date,
            "month_value": month_value,
            "month_start": month_start,
            "selected_teacher_id": selected_teacher_id,
            "availability_filter": availability_filter,
            "teacher_options": Teacher.objects.filter(is_active=True).select_related("user").order_by(
                "user__first_name", "user__last_name"
            ),
            "window_start": window_start,
            "window_end": window_end,
            "rows": rows,
            "total_teachers": len(rows),
            "total_classes": total_classes,
            "available_count": available_count,
            "busy_count": busy_count,
        }
        return render(request, self.template_name, context)






class AdminReportManagementView(AdminRequiredMixin, View):
    """Filtered LMS operations report with student-dependent teacher/subject filters."""
    template_name = "admin_portal/reports/index.html"

    def get(self, request):
        from apps.students.models import Student, StudentSubjectTeacher
        from apps.subjects.models import Subject
        from apps.teachers.models import TeacherSubject
        from apps.billing.models import (
            FeeStatement, FeeStatementStatus, FeePaymentStatus, PaymentTransactionStatus,
        )

        today = timezone.localdate()
        month_value = request.GET.get("month") or today.strftime("%Y-%m")
        try:
            month_start = datetime.strptime(month_value, "%Y-%m").date().replace(day=1)
        except ValueError:
            month_start = today.replace(day=1)
            month_value = month_start.strftime("%Y-%m")
        next_month = (
            month_start.replace(year=month_start.year + 1, month=1)
            if month_start.month == 12
            else month_start.replace(month=month_start.month + 1)
        )
        month_end = next_month - timedelta(days=1)

        student_id = request.GET.get("student", "").strip()
        teacher_id = request.GET.get("teacher", "").strip()
        subject_id = request.GET.get("subject", "").strip()
        attendance_filter = request.GET.get("attendance", "").strip().upper()
        session_filter = request.GET.get("session_status", "").strip().upper()

        # Build the dropdown relationship from active student-subject-teacher assignments.
        active_mappings = StudentSubjectTeacher.objects.filter(
            is_active=True, student__is_active=True, teacher__is_active=True,
            subject__is_active=True,
        ).select_related("student", "teacher__user", "subject").order_by(
            "student__first_name", "student__last_name", "subject__subject_name"
        )

        student_map = {}
        filter_map = []
        for mapping in active_mappings:
            student_map[mapping.student_id] = mapping.student
            filter_map.append({
                "student_id": mapping.student_id,
                "teacher_id": mapping.teacher_id,
                "subject_id": mapping.subject_id,
                "teacher_name": mapping.teacher.user.get_full_name() or mapping.teacher.user.email,
                "subject_name": mapping.subject.subject_name,
            })
        student_options = sorted(
            student_map.values(),
            key=lambda student: (student.first_name.lower(), student.last_name.lower())
        )

        # Session history is retained even if the mapping/student was deactivated later.
        mappings = StudentSubjectTeacher.objects.all().select_related(
            "student", "subject", "teacher__user"
        )
        if student_id.isdigit():
            mappings = mappings.filter(student_id=int(student_id))
        if teacher_id.isdigit():
            mappings = mappings.filter(teacher_id=int(teacher_id))
        if subject_id.isdigit():
            mappings = mappings.filter(subject_id=int(subject_id))
        mapping_ids = mappings.values_list("pk", flat=True)

        sessions = ClassSession.objects.filter(
            scheduled_date__range=(month_start, month_end),
            timetable_slot__timetable__academic_mapping_id__in=mapping_ids,
        ).select_related(
            "timetable_slot__timetable__academic_mapping__student",
            "timetable_slot__timetable__academic_mapping__subject",
            "timetable_slot__timetable__academic_mapping__teacher__user",
        ).prefetch_related(
            "attendance__marked_by",
            "fee_statement_item__statement__payment",
            "fee_statement_item__statement__gateway_transactions",
        ).order_by("scheduled_date", "start_time")

        session_rows = []
        for session in sessions:
            mapping = session.timetable_slot.timetable.academic_mapping
            attendance = getattr(session, "attendance", None)
            attendance_status = attendance.status if attendance else "NOT_MARKED"
            if attendance_filter and attendance_status != attendance_filter:
                continue
            if session_filter and session.status != session_filter:
                continue

            fee_item = getattr(session, "fee_statement_item", None)
            statement = fee_item.statement if fee_item else None
            payment = getattr(statement, "payment", None) if statement else None
            payment_status = payment.status if payment else "Not billed"
            if statement and statement.net_payable <= 0:
                payment_status = "Covered by advance"
            if statement and any(
                transaction.status == PaymentTransactionStatus.COMPLETED
                for transaction in statement.gateway_transactions.all()
            ):
                payment_status = FeePaymentStatus.PAID

            actual_minutes = None
            if session.started_at and session.completed_at:
                actual_minutes = max(
                    0, int((session.completed_at - session.started_at).total_seconds() // 60)
                )

            session_rows.append({
                "date": session.scheduled_date,
                "student": str(mapping.student),
                "student_code": mapping.student.student_code,
                "subject": mapping.subject.subject_name,
                "teacher": mapping.teacher.user.get_full_name() or mapping.teacher.user.email,
                "scheduled_start": session.start_time,
                "scheduled_end": session.end_time,
                "time_in": timezone.localtime(session.started_at) if session.started_at else None,
                "time_out": timezone.localtime(session.completed_at) if session.completed_at else None,
                "duration": actual_minutes,
                "session_status": session.get_status_display(),
                "attendance_status": attendance_status,
                "attendance_marked_by": (
                    attendance.marked_by.get_full_name() or attendance.marked_by.email
                    if attendance else ""
                ),
                "attendance_marked_at": (
                    timezone.localtime(attendance.marked_at) if attendance else None
                ),
                "fee_rate": mapping.fee_per_session,
                "session_fee": fee_item.amount if fee_item else None,
                "payment_status": payment_status,
            })

        # Current assignment register; independent from sessions held in this month.
        assignment_qs = StudentSubjectTeacher.objects.filter(
            is_active=True, student__is_active=True,
            teacher__is_active=True, subject__is_active=True,
        ).select_related("student", "subject", "teacher__user")
        if student_id.isdigit():
            assignment_qs = assignment_qs.filter(student_id=int(student_id))
        if teacher_id.isdigit():
            assignment_qs = assignment_qs.filter(teacher_id=int(teacher_id))
        if subject_id.isdigit():
            assignment_qs = assignment_qs.filter(subject_id=int(subject_id))
        assignment_rows = list(assignment_qs.order_by(
            "student__first_name", "student__last_name", "subject__subject_name"
        ))

        # Fee statements for the selected month and selected academic mappings.
        fee_statements = FeeStatement.objects.filter(
            status__in=(FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED),
            billing_cycle__start_date__lte=month_end,
            billing_cycle__end_date__gte=month_start,
            billing_cycle__academic_mapping_id__in=mapping_ids,
        ).select_related(
            "billing_cycle__academic_mapping__student",
            "billing_cycle__academic_mapping__subject",
            "billing_cycle__academic_mapping__teacher__user",
            "payment",
        ).prefetch_related("gateway_transactions").order_by("-created_at")

        fee_rows = []
        for statement in fee_statements:
            mapping = statement.billing_cycle.academic_mapping
            payment = getattr(statement, "payment", None)
            status = payment.get_status_display() if payment else "Pending"
            if statement.net_payable <= 0:
                status = "Covered by advance"
            if any(
                transaction.status == PaymentTransactionStatus.COMPLETED
                for transaction in statement.gateway_transactions.all()
            ):
                status = "Paid"
            fee_rows.append({
                "student": mapping.student,
                "subject": mapping.subject,
                "teacher": mapping.teacher,
                "cycle": statement.billing_cycle,
                "gross": statement.gross_amount,
                "advance": statement.advance_applied,
                "net": statement.net_payable,
                "statement_status": statement.get_status_display(),
                "payment_status": status,
            })

        billed = sum((row["net"] for row in fee_rows), 0)
        collected = sum((row["net"] for row in fee_rows if row["payment_status"] == "Paid"), 0)
        present_count = sum(1 for row in session_rows if row["attendance_status"] == AttendanceStatus.PRESENT)
        absent_count = sum(1 for row in session_rows if row["attendance_status"] == AttendanceStatus.ABSENT)
        completed_count = sum(1 for row in session_rows if row["session_status"] == "Completed")

        if request.GET.get("export") == "csv":
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = (
                f'attachment; filename="LMS_session_report_{month_value}.csv"'
            )
            response.write("\ufeff")
            writer = csv.writer(response)
            writer.writerow([
                "Date", "Student", "Admission ID", "Subject", "Assigned Teacher",
                "Scheduled Start", "Scheduled End", "Actual Time In", "Actual Time Out",
                "Actual Duration (minutes)", "Session Status", "Attendance",
                "Attendance Marked By", "Attendance Marked At", "Fee Per Session",
                "Session Fee", "Payment Status",
            ])
            for row in session_rows:
                writer.writerow([
                    row["date"], row["student"], row["student_code"], row["subject"],
                    row["teacher"], row["scheduled_start"], row["scheduled_end"],
                    row["time_in"], row["time_out"], row["duration"],
                    row["session_status"], row["attendance_status"],
                    row["attendance_marked_by"], row["attendance_marked_at"],
                    row["fee_rate"], row["session_fee"], row["payment_status"],
                ])
            writer.writerow([])
            writer.writerow(["STUDENT SUBJECT AND TEACHER ASSIGNMENTS"])
            writer.writerow([
                "Student", "Admission ID", "Subject", "Assigned Teacher",
                "Assigned Date", "Fee Per Class", "Billing Threshold", "Enrollment Advance",
            ])
            for mapping in assignment_rows:
                writer.writerow([
                    mapping.student, mapping.student.student_code, mapping.subject,
                    mapping.teacher, mapping.assigned_at, mapping.fee_per_session,
                    mapping.billing_threshold_sessions, mapping.enrollment_advance_amount,
                ])
            writer.writerow([])
            writer.writerow(["FEE STATEMENTS AND PAYMENTS"])
            writer.writerow([
                "Student", "Subject", "Teacher", "Billing Period Start",
                "Billing Period End", "Gross Fee", "Advance Used", "Net Payable",
                "Statement Status", "Payment Status",
            ])
            for fee_row in fee_rows:
                writer.writerow([
                    fee_row["student"], fee_row["subject"], fee_row["teacher"],
                    fee_row["cycle"].start_date, fee_row["cycle"].end_date,
                    fee_row["gross"], fee_row["advance"], fee_row["net"],
                    fee_row["statement_status"], fee_row["payment_status"],
                ])
            return response

        # Dropdown options are constrained to valid active mappings.
        selected_student = int(student_id) if student_id.isdigit() else None
        selected_teacher = int(teacher_id) if teacher_id.isdigit() else None
        selected_subject = int(subject_id) if subject_id.isdigit() else None
        selected_student_name = student_map[selected_student].__str__() if selected_student in student_map else ""

        context = {
            "month_value": month_value,
            "month_label": month_start.strftime("%B %Y"),
            "student_options": student_options,
            "selected_student": selected_student or "",
            "selected_student_name": selected_student_name,
            "selected_teacher": selected_teacher or "",
            "selected_subject": selected_subject or "",
            "attendance_filter": attendance_filter,
            "session_filter": session_filter,
            "filter_map": filter_map,
            "session_rows": session_rows,
            "assignment_rows": assignment_rows,
            "fee_rows": fee_rows,
            "session_count": len(session_rows),
            "completed_count": completed_count,
            "present_count": present_count,
            "absent_count": absent_count,
            "fee_billed": billed,
            "fee_collected": collected,
            "fee_outstanding": max(0, billed - collected),
        }
        return render(request, self.template_name, context)


class AdminFeeReportView(AdminRequiredMixin, View):
    template_name = "admin_portal/reports/fee_report.html"

    def get(self, request):
        from apps.billing.models import FeeStatement, FeeStatementStatus, FeePaymentStatus

        status_filter = request.GET.get("status", "all")
        search = request.GET.get("q", "").strip()

        statements = FeeStatement.objects.filter(
            status__in=(FeeStatementStatus.APPROVED, FeeStatementStatus.NOTIFIED)
        ).select_related(
            "billing_cycle__academic_mapping__student",
            "billing_cycle__academic_mapping__subject",
            "billing_cycle__academic_mapping__teacher__user",
        ).order_by("-billing_cycle__notification_date", "-created_at")

        rows = []
        for statement in statements:
            mapping = statement.billing_cycle.academic_mapping
            payment = getattr(statement, "payment", None)
            payment_status = payment.status if payment else "PENDING"
            if statement.net_payable <= 0:
                payment_status = "COVERED_BY_ADVANCE"
            if status_filter == "paid" and payment_status != FeePaymentStatus.PAID:
                continue
            if status_filter == "receipt" and payment_status != FeePaymentStatus.RECEIPT_SUBMITTED:
                continue
            if status_filter == "covered" and payment_status != "COVERED_BY_ADVANCE":
                continue
            if status_filter == "pending" and payment_status in (
                FeePaymentStatus.PAID, FeePaymentStatus.RECEIPT_SUBMITTED, "COVERED_BY_ADVANCE"
            ):
                continue
            search_text = f"{mapping.student} {mapping.subject} {mapping.teacher}".lower()
            if search and search.lower() not in search_text:
                continue
            gateway_transaction = statement.gateway_transactions.select_related("receipt").order_by("-initiated_at").first()
            rows.append({
                "statement": statement,
                "mapping": mapping,
                "payment": payment,
                "gateway_transaction": gateway_transaction,
                "payment_status": payment_status,
            })

        return render(request, self.template_name, {
            "rows": rows,
            "status_filter": status_filter,
            "search": search,
            "paid_count": sum(1 for row in rows if row["payment_status"] == FeePaymentStatus.PAID),
            "receipt_count": sum(1 for row in rows if row["payment_status"] == FeePaymentStatus.RECEIPT_SUBMITTED),
            "pending_count": sum(1 for row in rows if row["payment_status"] not in (
                FeePaymentStatus.PAID, FeePaymentStatus.RECEIPT_SUBMITTED, "COVERED_BY_ADVANCE"
            )),
        })


class AdminStudentReportView(AdminRequiredMixin, View):
    template_name = "admin_portal/reports/student_report.html"

    def get(self, request):
        from datetime import date, timedelta
        from apps.students.models import StudentSubjectTeacher

        today = timezone.localdate()
        month_value = request.GET.get("month") or today.strftime("%Y-%m")
        try:
            month_start = datetime.strptime(month_value, "%Y-%m").date().replace(day=1)
        except ValueError:
            month_start = today.replace(day=1)
            month_value = month_start.strftime("%Y-%m")

        if month_start.month == 12:
            next_month = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month = month_start.replace(month=month_start.month + 1)
        month_end = next_month - timedelta(days=1)

        mappings = StudentSubjectTeacher.objects.filter(
            is_active=True
        ).select_related("student", "subject", "teacher__user").order_by(
            "student__first_name", "subject__subject_name"
        )

        rows = []
        total_scheduled = 0
        total_present = 0
        for mapping in mappings:
            sessions = list(
                ClassSession.objects.filter(
                    timetable_slot__timetable__academic_mapping=mapping,
                    scheduled_date__range=(month_start, month_end),
                ).select_related("timetable_slot__timetable")
                .prefetch_related("attendance")
                .order_by("scheduled_date", "start_time")
            )
            scheduled = [
                session for session in sessions
                if session.status != ClassSessionStatus.CANCELLED
            ]
            present = sum(
                1 for session in scheduled
                if getattr(getattr(session, "attendance", None), "status", None)
                == AttendanceStatus.PRESENT
            )
            total_scheduled += len(scheduled)
            total_present += present
            rows.append({
                "mapping": mapping,
                "sessions": sessions,
                "scheduled_count": len(scheduled),
                "present_count": present,
                "other_count": len(scheduled) - present,
            })

        return render(request, self.template_name, {
            "rows": rows,
            "month_value": month_value,
            "month_start": month_start,
            "total_scheduled": total_scheduled,
            "total_present": total_present,
        })
