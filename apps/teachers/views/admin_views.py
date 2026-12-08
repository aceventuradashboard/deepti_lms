from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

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
        status = request.GET.get("status", "")

        if query:
            teachers = teachers.filter(
                Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
                | Q(user__email__icontains=query)
                | Q(specialization__icontains=query)
                | Q(qualification__icontains=query)
            )

        if status == "active":
            teachers = teachers.filter(is_active=True)

        elif status == "inactive":
            teachers = teachers.filter(is_active=False)

        paginator = Paginator(teachers, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context = {
            "page_obj": page_obj,
            "search_query": query,
            "selected_status": status,
            "total_teachers": Teacher.objects.count(),
            "active_teachers": Teacher.objects.filter(
                is_active=True
            ).count(),
            "inactive_teachers": Teacher.objects.filter(
                is_active=False
            ).count(),
            "available_subjects": Subject.objects.filter(
                is_active=True
            ).count(),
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
            Teacher.objects.select_related("user"),
            pk=pk
        )

        subject_mappings = list(
            teacher.subject_mappings
            .select_related("subject")
            .all()
        )

        student_mappings = list(
            teacher.student_mappings
            .select_related(
                "student",
                "subject",
            )
            .prefetch_related(
                "timetable__weekly_slots__sessions__attendance",
                "timetable__weekly_slots__sessions__teacher_remark",
            )
            .all()
        )

        students = {}
        sessions = []

        for mapping in student_mappings:

            student = mapping.student

            if student.pk not in students:
                students[student.pk] = {
                    "student": student,
                    "mappings": [],
                }

            students[student.pk]["mappings"].append(mapping)

            timetable = getattr(mapping, "timetable", None)

            mapping.profile_timetable = timetable
            mapping.profile_slots = []

            if not timetable:
                continue

            for slot in timetable.weekly_slots.all():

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

                    sessions.append({
                        "session": session,
                        "student": student,
                        "mapping": mapping,
                        "attendance": attendance,
                        "remark": remark,
                    })

        # Chronological history: oldest session first.
        sessions.sort(
            key=lambda item: (
                item["session"].scheduled_date,
                item["session"].start_time
            )
        )

        status_counts = {
            "scheduled": 0,
            "started": 0,
            "completed": 0,
            "cancelled": 0,
            "missed": 0,
        }

        present_count = 0
        absent_count = 0
        remark_count = 0

        for item in sessions:

            status = item["session"].status

            if status == ClassSessionStatus.SCHEDULED:
                status_counts["scheduled"] += 1

            elif status == ClassSessionStatus.STARTED:
                status_counts["started"] += 1

            elif status == ClassSessionStatus.COMPLETED:
                status_counts["completed"] += 1

            elif status == ClassSessionStatus.CANCELLED:
                status_counts["cancelled"] += 1

            elif status == ClassSessionStatus.MISSED:
                status_counts["missed"] += 1

            if item["attendance"]:
                if item["attendance"].status == "PRESENT":
                    present_count += 1
                elif item["attendance"].status == "ABSENT":
                    absent_count += 1

            if item["remark"]:
                remark_count += 1

        teacher_room = TeacherRoom.objects.filter(
            teacher=teacher
        ).first()

        context = {
            "teacher": teacher,
            "teacher_room": teacher_room,
            "subject_mappings": subject_mappings,
            "student_mappings": student_mappings,
            "students": list(students.values()),
            "sessions": sessions,
            "total_subjects": sum(
                1 for mapping in subject_mappings
                if mapping.is_active
            ),
            "total_students": len(students),
            "total_sessions": len(sessions),
            "scheduled_count": status_counts["scheduled"],
            "started_count": status_counts["started"],
            "completed_count": status_counts["completed"],
            "cancelled_count": status_counts["cancelled"],
            "missed_count": status_counts["missed"],
            "present_count": present_count,
            "absent_count": absent_count,
            "remark_count": remark_count,
        }

        return render(
            request,
            self.template_name,
            context
        )