
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.accounts.permissions import AdminRequiredMixin

from apps.subjects.models import Subject
from apps.subjects.forms import SubjectForm


class SubjectListView(AdminRequiredMixin, View):

    template_name = "admin_portal/subjects/list.html"

    def get(self, request):

        subjects = Subject.objects.all().order_by(
            "subject_name"
        )

        query = request.GET.get("q", "").strip()
        status = request.GET.get("status", "")

        if query:
            subjects = subjects.filter(
                Q(subject_code__icontains=query)
                | Q(subject_name__icontains=query)
                | Q(description__icontains=query)
            )

        if status == "active":
            subjects = subjects.filter(is_active=True)

        elif status == "inactive":
            subjects = subjects.filter(is_active=False)

        paginator = Paginator(subjects, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context = {
            "page_obj": page_obj,
            "search_query": query,
            "selected_status": status,

            "total_subjects": Subject.objects.count(),

            "active_subjects": Subject.objects.filter(
                is_active=True
            ).count(),

            "inactive_subjects": Subject.objects.filter(
                is_active=False
            ).count(),
        }

        return render(
            request,
            self.template_name,
            context
        )


class SubjectCreateView(AdminRequiredMixin, View):

    template_name = "admin_portal/subjects/form.html"

    def get(self, request):

        return render(
            request,
            self.template_name,
            {
                "form": SubjectForm(),
                "page_heading": "Add Subject",
                "is_create": True,
            }
        )

    def post(self, request):

        form = SubjectForm(request.POST)

        if form.is_valid():

            subject = form.save()

            messages.success(
                request,
                f"{subject.subject_name} created successfully."
            )

            return redirect("subjects:subject_list")

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "page_heading": "Add Subject",
                "is_create": True,
            }
        )


class SubjectUpdateView(AdminRequiredMixin, View):

    template_name = "admin_portal/subjects/form.html"

    def get(self, request, pk):

        subject = get_object_or_404(
            Subject,
            pk=pk
        )

        form = SubjectForm(instance=subject)

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "page_heading": "Edit Subject",
                "subject": subject,
                "is_create": False,
            }
        )

    def post(self, request, pk):

        subject = get_object_or_404(
            Subject,
            pk=pk
        )

        form = SubjectForm(
            request.POST,
            instance=subject
        )

        if form.is_valid():

            updated_subject = form.save()

            messages.success(
                request,
                f"{updated_subject.subject_name} updated successfully."
            )

            return redirect("subjects:subject_list")

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "page_heading": "Edit Subject",
                "subject": subject,
                "is_create": False,
            }
        )


class SubjectToggleActiveView(AdminRequiredMixin, View):

    http_method_names = ["post"]

    def post(self, request, pk):

        subject = get_object_or_404(
            Subject,
            pk=pk
        )

        subject.is_active = not subject.is_active

        subject.save(
            update_fields=["is_active", "updated_at"]
        )

        status = (
            "activated"
            if subject.is_active
            else "deactivated"
        )

        messages.success(
            request,
            f"{subject.subject_name} {status} successfully."
        )

        return redirect("subjects:subject_list")
