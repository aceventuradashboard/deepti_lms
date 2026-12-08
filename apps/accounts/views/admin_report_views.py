from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.shortcuts import render
from django.utils import timezone
from django.views import View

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
    template_name = "admin_portal/reports/index.html"

    def get(self, request):
        return render(request, self.template_name)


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
