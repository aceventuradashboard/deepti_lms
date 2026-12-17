from datetime import date
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.utils import timezone

from apps.accounts.permissions import AdminRequiredMixin
from apps.subjects.models import Subject
from apps.teachers.models import Teacher, TeacherSubject
from apps.teachers.forms import TeacherForm
from apps.meetings.models import TeacherRoom
from apps.scheduling.models import ClassSessionStatus


class TeacherListView(AdminRequiredMixin, View):

    template_name = "admin_portal/teachers/list.html"

    def get(self, request):

        teachers = Teacher.objects.select_related(
            "user",
            "livekit_room",
        ).prefetch_related(
            "subject_mappings__subject"
        ).order_by(
            "-created_at",
            "-pk"
        )

        query = request.GET.get("q", "").strip()
        subject_id = request.GET.get("subject", "").strip()
        has_filters = bool(query or subject_id.isdigit())

        if not has_filters:
            teachers = Teacher.objects.none()
        else:
            if query:
                teachers = teachers.filter(
                    Q(user__first_name__icontains=query)
                    | Q(user__last_name__icontains=query)
                    | Q(user__email__icontains=query)
                )
            if subject_id.isdigit():
                teachers = teachers.filter(
                    subject_mappings__subject_id=int(subject_id),
                    subject_mappings__is_active=True,
                )
            teachers = teachers.distinct()

        paginator = Paginator(teachers, 10)
        page_obj = paginator.get_page(request.GET.get("page"))

        context = {
            "page_obj": page_obj,
            "search_query": query,
            "selected_subject": subject_id,
            "subjects": Subject.objects.filter(is_active=True).order_by("subject_name"),
            "has_filters": has_filters,
        }

        return render(request, self.template_name, context)


class TeacherCreateView(AdminRequiredMixin, View):

    def get(self, request):
        messages.info(
            request,
            "Create the teacher's login account through User Management."
        )
        return redirect("accounts:user_create")

    def post(self, request):
        return redirect("accounts:user_create")


class TeacherUpdateView(AdminRequiredMixin, View):

    template_name = "admin_portal/teachers/form.html"

    def get_context(self, teacher, form):

        teacher_room = TeacherRoom.objects.filter(
            teacher=teacher
        ).first()

        session_count = teacher.student_mappings.filter(
            is_active=True
        ).aggregate(
            total=Count(
                "timetable__weekly_slots__sessions",
                distinct=True
            )
        )["total"] or 0

        return {
            "form": form,
            "page_heading": "Edit Teacher",
            "teacher": teacher,
            "teacher_room": teacher_room,
            "session_count": session_count,
            "is_create": False,
        }

    def get(self, request, pk):

        teacher = get_object_or_404(
            Teacher.objects.select_related("user"),
            pk=pk
        )

        form = TeacherForm(instance=teacher)

        return render(
            request,
            self.template_name,
            self.get_context(teacher, form)
        )

    def post(self, request, pk):

        teacher = get_object_or_404(
            Teacher,
            pk=pk
        )

        form = TeacherForm(
            request.POST,
            instance=teacher
        )

        if form.is_valid():

            with transaction.atomic():

                teacher = form.save()

                selected_subjects = form.cleaned_data["subjects"]

                selected_ids = list(
                    selected_subjects.values_list(
                        "id",
                        flat=True
                    )
                )

                TeacherSubject.objects.filter(
                    teacher=teacher
                ).exclude(
                    subject_id__in=selected_ids
                ).update(is_active=False)

                for subject in selected_subjects:

                    TeacherSubject.objects.update_or_create(
                        teacher=teacher,
                        subject=subject,
                        defaults={"is_active": True},
                    )

            messages.success(
                request,
                f"{teacher} updated successfully."
            )

            return redirect(
                "teachers:teacher_update",
                pk=teacher.pk
            )

        return render(
            request,
            self.template_name,
            self.get_context(teacher, form)
        )


class TeacherToggleActiveView(AdminRequiredMixin, View):

    http_method_names = ["post"]

    def post(self, request, pk):

        teacher = get_object_or_404(
            Teacher,
            pk=pk
        )

        teacher.is_active = not teacher.is_active

        teacher.save(
            update_fields=["is_active", "updated_at"]
        )

        messages.success(
            request,
            f"{teacher} status updated successfully."
        )

        return redirect("teachers:teacher_list")


class TeacherDetailView(AdminRequiredMixin, View):

    template_name = "admin_portal/teachers/detail.html"

    def get(self, request, pk):
        teacher = get_object_or_404(
            Teacher.objects.select_related("user"), pk=pk
        )

        subject_mappings = list(
            teacher.subject_mappings.select_related("subject").all()
        )
        student_mappings = list(
            teacher.student_mappings
            .select_related("student", "student__parent", "subject")
            .prefetch_related(
                "timetable__weekly_slots__sessions__attendance",
                "timetable__weekly_slots__sessions__teacher_remark",
                "timetable__weekly_slots__sessions__participant_logs",
                "timetable__weekly_slots__sessions__uploaded_notes",
            )
            .all()
        )

        students = {}
        all_sessions = []
        for mapping in student_mappings:
            student = mapping.student
            students.setdefault(student.pk, {"student": student, "mappings": []})
            students[student.pk]["mappings"].append(mapping)
            timetable = getattr(mapping, "timetable", None)
            mapping.profile_timetable = timetable
            mapping.profile_slots = list(timetable.weekly_slots.all()) if timetable else []
            for slot in mapping.profile_slots:
                for session in slot.sessions.all():
                    logs = list(session.participant_logs.all())
                    teacher_logs = [log for log in logs if log.participant_role == "TEACHER"]
                    student_logs = [log for log in logs if log.participant_role == "STUDENT"]
                    notes = list(session.uploaded_notes.all())
                    all_sessions.append({
                        "session": session, "student": student, "mapping": mapping,
                        "attendance": getattr(session, "attendance", None),
                        "remark": getattr(session, "teacher_remark", None),
                        "teacher_logs": teacher_logs, "student_logs": student_logs,
                        "notes": notes, "note_count": len(notes),
                    })

        all_sessions.sort(key=lambda item: (item["session"].scheduled_date, item["session"].start_time), reverse=True)

        status_counts = {"scheduled": 0, "started": 0, "completed": 0, "cancelled": 0, "missed": 0}
        present_count = absent_count = remark_count = note_count = 0
        for item in all_sessions:
            status = item["session"].status.lower()
            if status in status_counts:
                status_counts[status] += 1
            if item["attendance"]:
                if item["attendance"].status == "PRESENT": present_count += 1
                elif item["attendance"].status == "ABSENT": absent_count += 1
            if item["remark"]: remark_count += 1
            note_count += item["note_count"]

        # These filters apply consistently to class history, uploaded notes and remarks.
        today = timezone.localdate()
        selected_month = request.GET.get("month", "").strip()
        selected_day = request.GET.get("day", "").strip()
        selected_student = request.GET.get("student", "").strip()
        visible_sessions = all_sessions

        if selected_student.isdigit():
            visible_sessions = [
                item for item in visible_sessions
                if str(item["student"].pk) == selected_student
            ]
        else:
            selected_student = ""

        try:
            if selected_day:
                selected_date = date.fromisoformat(selected_day)
                visible_sessions = [
                    item for item in visible_sessions
                    if item["session"].scheduled_date == selected_date
                ]
            if selected_month:
                year, month = [int(part) for part in selected_month.split("-")]
                if not 1 <= month <= 12:
                    raise ValueError("Invalid month")
                visible_sessions = [
                    item for item in visible_sessions
                    if item["session"].scheduled_date.year == year
                    and item["session"].scheduled_date.month == month
                ]
        except (ValueError, TypeError):
            selected_month = ""
            selected_day = ""
            visible_sessions = all_sessions
            if selected_student:
                visible_sessions = [
                    item for item in visible_sessions
                    if str(item["student"].pk) == selected_student
                ]

        # Monthly attendance KPI follows the selected month; otherwise it shows
        # the current calendar month. The activity filters remain independent.
        monthly_reference = today
        if selected_month:
            try:
                year, month = [int(part) for part in selected_month.split("-")]
                monthly_reference = date(year, month, 1)
            except (ValueError, TypeError):
                monthly_reference = today

        monthly_attended_count = sum(
            1 for item in all_sessions
            if item["session"].scheduled_date.year == monthly_reference.year
            and item["session"].scheduled_date.month == monthly_reference.month
            and (not selected_student or str(item["student"].pk) == selected_student)
            and item["attendance"]
            and item["attendance"].status == "PRESENT"
        )
        filtered_students = [
            item for item in students.values()
            if not selected_student or str(item["student"].pk) == selected_student
        ]
        filtered_present_count = sum(
            1 for item in visible_sessions
            if item["attendance"] and item["attendance"].status == "PRESENT"
        )
        filtered_absent_count = sum(
            1 for item in visible_sessions
            if item["attendance"] and item["attendance"].status == "ABSENT"
        )

        context = {
            "teacher": teacher,
            "subject_mappings": subject_mappings,
            "student_mappings": student_mappings,
            "students": list(students.values()),
            "filtered_students": filtered_students,
            "sessions": visible_sessions,
            "all_sessions": all_sessions,
            "selected_month": selected_month,
            "selected_day": selected_day,
            "selected_student": selected_student,
            "monthly_reference": monthly_reference,
            "monthly_attended_count": monthly_attended_count,
            "filtered_present_count": filtered_present_count,
            "filtered_absent_count": filtered_absent_count,
            "filtered_session_count": len(visible_sessions),
            "filtered_note_count": sum(item["note_count"] for item in visible_sessions),
            "total_subjects": sum(1 for mapping in subject_mappings if mapping.is_active),
            "total_students": len(students),
            "total_sessions": len(all_sessions),
            "completed_count": status_counts["completed"],
            "cancelled_count": status_counts["cancelled"],
            "missed_count": status_counts["missed"],
            "present_count": present_count,
            "absent_count": absent_count,
            "remark_count": remark_count,
            "note_count": note_count,
        }
        return render(request, self.template_name, context)

