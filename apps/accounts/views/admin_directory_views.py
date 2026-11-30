
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import render
from django.views import View

from apps.accounts.permissions import AdminRequiredMixin
from apps.students.models import Student
from apps.teachers.models import Teacher
from apps.subjects.models import Subject


class AdminStudentDirectoryView(AdminRequiredMixin, View):
    """
    Student directory displayed inside the admin dashboard popup.
    Supports student name, subject and teacher filters.
    """

    template_name = "admin_portal/partials/student_directory.html"

    def get(self, request):

        students = Student.objects.all().prefetch_related(
            "academic_mappings__subject",
            "academic_mappings__teacher__user",
        ).select_related("parent").order_by(
            "first_name",
            "last_name"
        )

        query = request.GET.get("q", "").strip()
        subject_id = request.GET.get("subject", "").strip()
        teacher_id = request.GET.get("teacher", "").strip()

        if query:
            students = students.filter(
                Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(student_code__icontains=query)
                | Q(parent__first_name__icontains=query)
                | Q(parent__last_name__icontains=query)
                | Q(parent__email__icontains=query)
            )

        if subject_id.isdigit():
            students = students.filter(
                academic_mappings__subject_id=int(subject_id),
                academic_mappings__is_active=True,
            )

        if teacher_id.isdigit():
            students = students.filter(
                academic_mappings__teacher_id=int(teacher_id),
                academic_mappings__is_active=True,
            )

        students = students.distinct()

        paginator = Paginator(students, 10)
        page_obj = paginator.get_page(request.GET.get("page"))

        subjects = Subject.objects.filter(
            student_mappings__is_active=True
        ).distinct().order_by("subject_name")

        teachers = Teacher.objects.filter(
            student_mappings__is_active=True
        ).select_related("user").distinct().order_by(
            "user__first_name",
            "user__last_name"
        )

        context = {
            "page_obj": page_obj,
            "students": page_obj.object_list,
            "subjects": subjects,
            "teachers": teachers,
            "search_query": query,
            "selected_subject": subject_id,
            "selected_teacher": teacher_id,
            "total_students": students.count(),
        }

        return render(request, self.template_name, context)


class AdminTeacherDirectoryView(AdminRequiredMixin, View):
    """
    Teacher directory displayed inside the admin dashboard popup.
    Supports teacher name and subject filters.
    """

    template_name = "admin_portal/partials/teacher_directory.html"

    def get(self, request):

        teachers = Teacher.objects.select_related(
            "user"
        ).prefetch_related(
            "subject_mappings__subject",
            "student_mappings__student",
        ).order_by(
            "user__first_name",
            "user__last_name"
        )

        query = request.GET.get("q", "").strip()
        subject_id = request.GET.get("subject", "").strip()

        if query:
            teachers = teachers.filter(
                Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query)
                | Q(user__email__icontains=query)
                | Q(qualification__icontains=query)
                | Q(specialization__icontains=query)
            )

        if subject_id.isdigit():
            teachers = teachers.filter(
                subject_mappings__subject_id=int(subject_id),
                subject_mappings__is_active=True,
            )

        teachers = teachers.distinct()

        paginator = Paginator(teachers, 10)
        page_obj = paginator.get_page(request.GET.get("page"))

        subjects = Subject.objects.filter(
            teacher_mappings__is_active=True
        ).distinct().order_by("subject_name")

        context = {
            "page_obj": page_obj,
            "teachers": page_obj.object_list,
            "subjects": subjects,
            "search_query": query,
            "selected_subject": subject_id,
            "total_teachers": teachers.count(),
        }

        return render(request, self.template_name, context)


class AdminSubjectDirectoryView(AdminRequiredMixin, View):
    """
    Subject directory displayed inside the admin dashboard popup.
    Displays the number of assigned teachers and students.
    """

    template_name = "admin_portal/partials/subject_directory.html"

    def get(self, request):

        subjects = Subject.objects.annotate(
            teacher_count=Count(
                "teacher_mappings",
                filter=Q(
                    teacher_mappings__is_active=True,
                    teacher_mappings__teacher__is_active=True,
                    teacher_mappings__teacher__user__is_active=True,
                ),
                distinct=True,
            ),
            student_count=Count(
                "student_mappings",
                filter=Q(
                    student_mappings__is_active=True,
                    student_mappings__student__is_active=True,
                ),
                distinct=True,
            ),
        ).order_by("subject_name")

        query = request.GET.get("q", "").strip()
        status = request.GET.get("status", "")

        if query:
            subjects = subjects.filter(
                Q(subject_name__icontains=query)
                | Q(subject_code__icontains=query)
            )

        if status == "active":
            subjects = subjects.filter(is_active=True)

        elif status == "inactive":
            subjects = subjects.filter(is_active=False)

        paginator = Paginator(subjects, 10)
        page_obj = paginator.get_page(request.GET.get("page"))

        context = {
            "page_obj": page_obj,
            "subjects": page_obj.object_list,
            "search_query": query,
            "selected_status": status,
            "total_subjects": subjects.count(),
        }

        return render(request, self.template_name, context)
