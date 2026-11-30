
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView
from django.contrib.auth.forms import SetPasswordForm
from apps.accounts.forms import UserCreateForm, UserUpdateForm
from apps.accounts.models import UserRole
from apps.accounts.permissions import AdminRequiredMixin

from apps.students.models import Student
from apps.teachers.models import Teacher
from apps.subjects.models import Subject
from apps.scheduling.models import ClassSession, ClassSessionStatus


User = get_user_model()


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    template_name = "admin_portal/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        today = timezone.localdate()
        current_time = timezone.localtime().time()

        # ------------------------------------------------
        # 1. DASHBOARD KPI COUNTS
        # ------------------------------------------------

        context["total_students"] = Student.objects.count()

        context["total_teachers"] = Teacher.objects.count()

        context["total_subjects"] = Subject.objects.count()

        context["today_class_count"] = ClassSession.objects.filter(
            scheduled_date=today
        ).count()

        # ------------------------------------------------
        # 2. TODAY'S CLASS SESSIONS
        # ------------------------------------------------

        today_sessions = (
            ClassSession.objects
            .filter(scheduled_date=today)
            .select_related(
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__teacher__user",
                "timetable_slot__timetable__academic_mapping__subject",
            )
            .order_by("start_time")
        )

        context["today_sessions"] = today_sessions

        # ------------------------------------------------
        # 3. ONGOING CLASSES
        # ------------------------------------------------

        context["ongoing_sessions"] = today_sessions.filter(
            status=ClassSessionStatus.STARTED
        )

        context["ongoing_count"] = (
            context["ongoing_sessions"].count()
        )

        # ------------------------------------------------
        # 4. UPCOMING CLASSES
        # ------------------------------------------------

        context["upcoming_sessions"] = today_sessions.filter(
            status=ClassSessionStatus.SCHEDULED,
            start_time__gt=current_time,
        )

        context["upcoming_count"] = (
            context["upcoming_sessions"].count()
        )

        # ------------------------------------------------
        # 5. COMPLETED CLASSES
        # ------------------------------------------------

        context["completed_sessions"] = today_sessions.filter(
            status=ClassSessionStatus.COMPLETED
        )

        context["completed_count"] = (
            context["completed_sessions"].count()
        )

        # ------------------------------------------------
        # 6. CANCELLED CLASSES
        # ------------------------------------------------
        # ------------------------------------------------
        # 6. CANCELLED CLASSES
        # ------------------------------------------------

        cancelled_sessions = (
            ClassSession.objects
            .filter(status=ClassSessionStatus.CANCELLED)
            .select_related(
                "timetable_slot__timetable__academic_mapping__student",
                "timetable_slot__timetable__academic_mapping__teacher__user",
                "timetable_slot__timetable__academic_mapping__subject",
                "cancelled_by",
            )
            .order_by("-scheduled_date", "-start_time")
        )

        context["cancelled_sessions"] = cancelled_sessions[:50]
        context["cancelled_count"] = cancelled_sessions.count()
        # ------------------------------------------------
        # 7. MISSED CLASSES
        # ------------------------------------------------

        context["missed_sessions"] = today_sessions.filter(
            status=ClassSessionStatus.MISSED
        )

        context["missed_count"] = (
            context["missed_sessions"].count()
        )

        # ------------------------------------------------
        # 8. DATE AND TIME
        # ------------------------------------------------

        context["dashboard_date"] = today
        context["dashboard_time"] = timezone.localtime()

        return context


class UserListView(AdminRequiredMixin, View):
    template_name = "admin_portal/users/list.html"

    def get(self, request):
        users = User.objects.all().order_by(
            "first_name",
            "last_name",
            "email"
        )

        query = request.GET.get("q", "").strip()
        role = request.GET.get("role", "")
        status = request.GET.get("status", "")

        if query:
            users = users.filter(
                Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(email__icontains=query)
                | Q(phone_number__icontains=query)
            )

        if role in UserRole.values:
            users = users.filter(role=role)

        if status == "active":
            users = users.filter(is_active=True)

        elif status == "inactive":
            users = users.filter(is_active=False)

        paginator = Paginator(users, 10)

        page_obj = paginator.get_page(
            request.GET.get("page")
        )

        context = {
            "page_obj": page_obj,
            "search_query": query,
            "selected_role": role,
            "selected_status": status,
            "role_choices": UserRole.choices,

            "total_users": User.objects.count(),

            "active_users": User.objects.filter(
                is_active=True
            ).count(),

            "inactive_users": User.objects.filter(
                is_active=False
            ).count(),

            "teacher_count": User.objects.filter(
                role=UserRole.TEACHER
            ).count(),

            "parent_count": User.objects.filter(
                role=UserRole.PARENT
            ).count(),
        }

        return render(
            request,
            self.template_name,
            context
        )


class UserCreateView(AdminRequiredMixin, View):
    template_name = "admin_portal/users/form.html"

    def get(self, request):
        return render(request, self.template_name, {
            "form": UserCreateForm(),
            "page_heading": "Add user",
            "is_create": True,
        })

    def post(self, request):
        form = UserCreateForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():

                    # Create the login account.
                    user = form.save()

                    # Automatically create the linked Teacher profile.
                    if user.role == UserRole.TEACHER:

                        Teacher.objects.get_or_create(
                            user=user,
                            defaults={
                                "qualification": form.cleaned_data.get(
                                    "qualification", ""
                                ),
                                "specialization": form.cleaned_data.get(
                                    "specialization", ""
                                ),
                                "experience_years": (
                                    form.cleaned_data.get(
                                        "experience_years"
                                    ) or 0
                                ),
                                "bio": form.cleaned_data.get(
                                    "bio", ""
                                ),
                                "is_active": user.is_active,
                            },
                        )

                messages.success(
                    request,
                    f"{user.get_full_name()} was created successfully."
                )

                return redirect("accounts:user_list")

            except Exception as e:
                messages.error(
                    request,
                    f"Unable to create user: {str(e)}"
                )

        return render(request, self.template_name, {
            "form": form,
            "page_heading": "Add user",
            "is_create": True,
        })


class UserUpdateView(AdminRequiredMixin, View):
    template_name = "admin_portal/users/form.html"

    def get_object(self, pk):
        return get_object_or_404(User, pk=pk)

    def get(self, request, pk):
        target = self.get_object(pk)

        return render(
            request,
            self.template_name,
            {
                "form": UserUpdateForm(instance=target),
                "page_heading": "Edit user",
                "target_user": target,
                "is_create": False,
            }
        )

    def post(self, request, pk):
        target = self.get_object(pk)

        form = UserUpdateForm(
            request.POST,
            instance=target
        )

        if form.is_valid():

            # Prevent an admin from disabling their own account
            # or changing their own role.
            if (
                target.pk == request.user.pk
                and (
                    not form.cleaned_data["is_active"]
                    or form.cleaned_data["role"] != request.user.role
                )
            ):
                form.add_error(
                    None,
                    "You cannot deactivate your own account "
                    "or change your own role."
                )

            # Protect superuser accounts.
            elif (
                target.is_superuser
                and not form.cleaned_data["is_active"]
            ):
                form.add_error(
                    "is_active",
                    "A superuser account cannot be deactivated here."
                )

            else:
                try:
                    with transaction.atomic():

                        # Saves User and linked Teacher profile.
                        updated = form.save()

                    messages.success(
                        request,
                        f"{updated.get_full_name()} was updated successfully."
                    )

                    return redirect("accounts:user_list")

                except Exception as e:
                    form.add_error(
                        None,
                        f"Unable to update user: {str(e)}"
                    )

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "page_heading": "Edit user",
                "target_user": target,
                "is_create": False,
            }
        )


class UserToggleActiveView(AdminRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)

        if target.pk == request.user.pk:
            messages.error(
                request,
                "You cannot deactivate your own account."
            )

        elif target.is_superuser:
            messages.error(
                request,
                "A superuser account cannot be deactivated here."
            )

        else:
            target.is_active = not target.is_active

            target.save(
                update_fields=["is_active", "updated_at"]
            )

            # Keep the linked Teacher profile status synchronized.
            if target.role == UserRole.TEACHER:
                Teacher.objects.filter(
                    user=target
                ).update(
                    is_active=target.is_active
                )

            state = (
                "activated"
                if target.is_active
                else "deactivated"
            )

            messages.success(
                request,
                f"{target.get_full_name()} was {state}."
            )

        return redirect("accounts:user_list")


class UserPasswordUpdateView(AdminRequiredMixin, View):
    template_name = "admin_portal/users/password_form.html"

    def get_object(self, pk):
        return get_object_or_404(User, pk=pk)

    def get(self, request, pk):
        target = self.get_object(pk)

        return render(
            request,
            self.template_name,
            {
                "form": SetPasswordForm(target),
                "target_user": target,
            }
        )

    def post(self, request, pk):
        target = self.get_object(pk)
        form = SetPasswordForm(target, request.POST)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                f"Password updated successfully for {target.get_full_name() or target.email}."
            )

            return redirect("accounts:user_list")

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "target_user": target,
            }
        )