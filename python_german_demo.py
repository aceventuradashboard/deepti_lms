# Run from the folder containing manage.py:
#   python manage.py shell < populate_german_demo.py
#
# Creates/reuses four synthetic students under George, assigns German to
# Devyani, creates November 2026 sessions/attendance, and creates billing
# cycles. It does NOT generate fake payments or receipts.

from datetime import date, time, datetime
from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User, UserRole
from apps.students.models import Student, StudentSubjectTeacher
from apps.subjects.models import Subject
from apps.teachers.models import Teacher, TeacherSubject
from apps.scheduling.models import Timetable, TimetableSlot, ClassSession, ClassSessionStatus
from apps.attendance.models import SessionAttendance, AttendanceStatus
from apps.billing.models import BillingCycle, BillingCycleStatus

DEMO_STUDENTS = [
    # student code, first name, last name, DOB, gender, present dates
    ("DEMO-GER-002", "Aanya", "Sharma", date(2012, 3, 14), "FEMALE",
     {date(2026, 11, 4), date(2026, 11, 11), date(2026, 11, 18), date(2026, 11, 25)}),
    ("DEMO-GER-003", "Aarav", "Mehta", date(2011, 7, 22), "MALE",
     {date(2026, 11, 4), date(2026, 11, 11), date(2026, 11, 18)}),
    ("DEMO-GER-004", "Myra", "Shah", date(2013, 1, 9), "FEMALE",
     {date(2026, 11, 4), date(2026, 11, 11)}),
    ("DEMO-GER-005", "Vihaan", "Patel", date(2012, 11, 3), "MALE",
     {date(2026, 11, 4)}),
]
SESSION_DATES = [
    date(2026, 11, 4),
    date(2026, 11, 11),
    date(2026, 11, 18),
    date(2026, 11, 25),
]

with transaction.atomic():
    parent = User.objects.filter(
        role=UserRole.PARENT, is_active=True,
        first_name__iexact="George"
    ).order_by("id").first()

    teacher_user = User.objects.filter(
        role=UserRole.TEACHER, is_active=True,
        first_name__iexact="Devyani"
    ).order_by("id").first()

    admin_user = User.objects.filter(
        role=UserRole.ADMIN, is_active=True
    ).order_by("id").first()

    if not parent:
        raise RuntimeError("Could not find active Parent user George.")
    if not teacher_user:
        raise RuntimeError("Could not find active Teacher user Devyani.")
    if not admin_user:
        raise RuntimeError("Could not find an active Admin user.")

    teacher, _ = Teacher.objects.get_or_create(
        user=teacher_user,
        defaults={
            "qualification": "Demo qualification",
            "specialization": "German Language",
            "experience_years": 2,
            "bio": "Synthetic teacher profile for LMS demonstration.",
            "is_active": True,
        },
    )

    subject, _ = Subject.objects.get_or_create(
        subject_name="German",
        defaults={
            "subject_code": "GER101",
            "description": "German language demo subject.",
            "is_active": True,
        },
    )

    teacher_subject, _ = TeacherSubject.objects.get_or_create(
        teacher=teacher,
        subject=subject,
        defaults={"is_active": True},
    )
    if not teacher_subject.is_active:
        teacher_subject.is_active = True
        teacher_subject.save(update_fields=["is_active", "updated_at"])

    results = []

    for code, first, last, dob, gender, present_dates in DEMO_STUDENTS:
        student, _ = Student.objects.get_or_create(
            student_code=code,
            defaults={
                "first_name": first,
                "last_name": last,
                "date_of_birth": dob,
                "gender": gender,
                "parent": parent,
                "address": "Synthetic LMS demonstration record",
                "notes": "Demo data only; not a real enrolment.",
                "is_active": True,
            },
        )
        # Keep existing demo student linked to George and active.
        changed = []
        if student.parent_id != parent.id:
            student.parent = parent
            changed.append("parent")
        if not student.is_active:
            student.is_active = True
            changed.append("is_active")
        if changed:
            student.save(update_fields=changed + ["updated_at"])

        mapping, _ = StudentSubjectTeacher.objects.get_or_create(
            student=student,
            subject=subject,
            defaults={
                "teacher": teacher,
                "fee_per_session": Decimal("500.00"),
                "billing_threshold_sessions": 1,
                "enrollment_advance_amount": Decimal("0.00"),
                "is_active": True,
            },
        )
        mapping_changed = []
        if mapping.teacher_id != teacher.id:
            mapping.teacher = teacher
            mapping_changed.append("teacher")
        if mapping.fee_per_session != Decimal("500.00"):
            mapping.fee_per_session = Decimal("500.00")
            mapping_changed.append("fee_per_session")
        if mapping.billing_threshold_sessions != 1:
            mapping.billing_threshold_sessions = 1
            mapping_changed.append("billing_threshold_sessions")
        if not mapping.is_active:
            mapping.is_active = True
            mapping_changed.append("is_active")
        if mapping_changed:
            mapping.save()

        timetable, _ = Timetable.objects.get_or_create(
            academic_mapping=mapping,
            defaults={
                "timezone": "Asia/Kolkata",
                "valid_from": date(2026, 11, 1),
                "is_active": True,
            },
        )
        if not timetable.is_active:
            timetable.is_active = True
            timetable.save(update_fields=["is_active", "updated_at"])

        # Wednesday is weekday=2. Slot save() calculates duration_minutes.
        slot, _ = TimetableSlot.objects.get_or_create(
            timetable=timetable,
            day_of_week=2,
            defaults={
                "start_time": time(17, 0),
                "end_time": time(17, 45),
                "is_active": True,
            },
        )
        if slot.start_time != time(17, 0) or slot.end_time != time(17, 45):
            slot.start_time = time(17, 0)
            slot.end_time = time(17, 45)
            slot.is_active = True
            slot.save()

        for session_date in SESSION_DATES:
            local_start = timezone.make_aware(
                datetime.combine(session_date, time(17, 0)),
                timezone=timezone.get_current_timezone(),
            )
            local_end = timezone.make_aware(
                datetime.combine(session_date, time(17, 45)),
                timezone=timezone.get_current_timezone(),
            )
            session, created = ClassSession.objects.get_or_create(
                timetable_slot=slot,
                scheduled_date=session_date,
                defaults={
                    "start_time": time(17, 0),
                    "end_time": time(17, 45),
                    "duration_minutes": 45,
                    "status": ClassSessionStatus.COMPLETED,
                    "started_at": local_start,
                    "completed_at": local_end,
                    "cancellation_reason": "",
                    "reinstatement_note": "",
                },
            )
            # Ensure a prior demo session is in completed state.
            session_fields = []
            if session.status != ClassSessionStatus.COMPLETED:
                session.status = ClassSessionStatus.COMPLETED
                session_fields.append("status")
            if not session.reinstatement_note:
                session.reinstatement_note = ""
                # No need to save an unchanged blank value.
            if session_fields:
                session.save(update_fields=session_fields + ["updated_at"])

            attendance_status = (
                AttendanceStatus.PRESENT
                if session_date in present_dates
                else AttendanceStatus.ABSENT
            )
            attendance, _ = SessionAttendance.objects.get_or_create(
                session=session,
                defaults={
                    "status": attendance_status,
                    "marked_by": teacher_user,
                    "notes": "Synthetic attendance for demo.",
                },
            )
            if (
                attendance.status != attendance_status
                or attendance.marked_by_id != teacher_user.id
            ):
                attendance.status = attendance_status
                attendance.marked_by = teacher_user
                attendance.notes = "Synthetic attendance for demo."
                attendance.save(update_fields=["status", "marked_by", "notes", "updated_at"])

        cycle, _ = BillingCycle.objects.get_or_create(
            academic_mapping=mapping,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 30),
            defaults={
                "notification_date": date(2026, 12, 4),
                "notification_time": time(9, 0),
                "parent_message": "Demo November German class fee statement.",
                "status": BillingCycleStatus.OPEN,
                "created_by": admin_user,
            },
        )
        results.append((student, mapping, cycle, len(present_dates)))

print("\nGERMAN DEMO DATA CREATED / REUSED")
print("Parent:", parent.get_full_name(), "| Teacher:", teacher_user.get_full_name())
print("Subject:", subject.subject_name, "| Fee per present class: Rs.500")
print("-" * 76)
for student, mapping, cycle, present_count in results:
    print(
        f"{student.student_code:14} {student.get_full_name():22} "
        f"Present={present_count} Absent={4-present_count} "
        f"Expected fee=Rs.{present_count * 500} "
        f"BillingCycle={cycle.id} ({cycle.status})"
    )
print("-" * 76)
print("Total expected fees: Rs.5000")
print("Next: Admin > Billing > Generate Fee Statement for each November cycle.")
print("No PhonePe payment, successful transaction or receipt was fabricated.")
