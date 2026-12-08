
from datetime import date, time
from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from apps.accounts.models import User, UserRole
from apps.students.models import Student, StudentSubjectTeacher
from apps.subjects.models import Subject
from apps.teachers.models import Teacher
from apps.scheduling.models import (
    Timetable,
    ClassSession,
    ClassSessionStatus,
)


class StudentForm(forms.ModelForm):

    class Meta:
        model = Student
        fields = [
            "student_code",
            "first_name",
            "last_name",
            "date_of_birth",
            "gender",
            "parent",
            "phone_number",
            "address",
            "is_active",
            "notes",
        ]

        widgets = {
            "student_code": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Example: STU001",
            }),
            "first_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter first name",
            }),
            "last_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter last name",
            }),
            "date_of_birth": forms.DateInput(attrs={
                "class": "form-control",
                "type": "date",
            }),
            "gender": forms.Select(attrs={
                "class": "form-select",
            }),
            "parent": forms.Select(attrs={
                "class": "form-select",
            }),
            "phone_number": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter contact number",
            }),
            "address": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Enter address",
            }),
            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
            "notes": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Additional information",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["parent"].queryset = User.objects.filter(
            role=UserRole.PARENT
        ).order_by("first_name", "last_name")

        self.fields["parent"].empty_label = "Select Parent Account"
        self.fields["gender"].empty_label = "Select Gender"

    def clean_student_code(self):
        student_code = self.cleaned_data["student_code"].strip().upper()

        existing = Student.objects.filter(
            student_code__iexact=student_code
        )

        if self.instance and self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise forms.ValidationError(
                "A student with this student ID already exists."
            )

        return student_code

    def clean_parent(self):
        parent = self.cleaned_data["parent"]

        if parent.role != UserRole.PARENT:
            raise forms.ValidationError(
                "Please select an account with the Parent role."
            )

        return parent

    def clean(self):
        cleaned_data = super().clean()

        first_name = cleaned_data.get("first_name")
        last_name = cleaned_data.get("last_name")

        if first_name:
            cleaned_data["first_name"] = first_name.strip()

        if last_name:
            cleaned_data["last_name"] = last_name.strip()

        return cleaned_data


class StudentSubjectTeacherForm(forms.ModelForm):

    valid_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            "class": "form-control cycle-start-date",
            "type": "date",
        })
    )

    valid_until = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            "class": "form-control cycle-end-date",
            "type": "date",
        })
    )

    sessions_data = forms.JSONField(
        required=False,
        initial=list,
        widget=forms.HiddenInput(attrs={
            "class": "sessions-data",
        })
    )

    class Meta:
        model = StudentSubjectTeacher

        fields = [
            "subject",
            "teacher",
            "fee_per_session",
            "enrollment_advance_amount",
            "is_active",
        ]

        widgets = {
            "subject": forms.Select(attrs={
                "class": "form-select subject-select",
            }),
            "teacher": forms.Select(attrs={
                "class": "form-select teacher-select",
            }),
            "fee_per_session": forms.NumberInput(attrs={
                "class": "form-control fee-per-session",
                "placeholder": "Fee per class",
                "min": "0",
                "step": "0.01",
            }),
            "enrollment_advance_amount": forms.NumberInput(attrs={
                "class": "form-control enrollment-advance",
                "placeholder": "Advance received during enrollment",
                "min": "0",
                "step": "0.01",
            }),
            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["subject"].queryset = Subject.objects.filter(
            is_active=True
        ).order_by("subject_name")

        self.fields["teacher"].queryset = Teacher.objects.filter(
            is_active=True,
            user__is_active=True
        ).order_by("user__first_name", "user__last_name")

        # Advance is optional. Blank input means zero advance.
        self.fields["enrollment_advance_amount"].required = False

        # On edit, load the complete session history into the calendar.
        # The hidden JSON is the editing payload; the database remains the
        # source of truth for status and attendance when saving.
        if self.instance and self.instance.pk and not self.is_bound:
            timetable = getattr(self.instance, "timetable", None)
            if timetable:
                self.fields["valid_from"].initial = timetable.valid_from
                self.fields["valid_until"].initial = timetable.valid_until
                persisted = []
                sessions = ClassSession.objects.filter(
                    timetable_slot__timetable=timetable
                ).select_related("attendance").order_by(
                    "scheduled_date", "start_time"
                )
                for session in sessions:
                    attendance = getattr(session, "attendance", None)
                    persisted.append({
                        "id": session.pk,
                        "date": session.scheduled_date.isoformat(),
                        "start_time": session.start_time.strftime("%H:%M"),
                        "end_time": session.end_time.strftime("%H:%M"),
                        "status": session.status,
                        "attendance": attendance.status if attendance else "",
                        "editable": session.status == ClassSessionStatus.SCHEDULED,
                    })
                self.fields["sessions_data"].initial = persisted

    def clean_enrollment_advance_amount(self):
        amount = self.cleaned_data.get("enrollment_advance_amount")

        if amount in (None, ""):
            return Decimal("0.00")

        if amount < 0:
            raise forms.ValidationError(
                "Advance amount cannot be negative."
            )

        return amount

    def clean(self):
        cleaned_data = super().clean()

        valid_from = cleaned_data.get("valid_from")
        valid_until = cleaned_data.get("valid_until")
        sessions = cleaned_data.get("sessions_data") or []

        if not isinstance(sessions, list):
            self.add_error(
                "sessions_data",
                "Invalid class schedule data."
            )
            return cleaned_data

        schedule_started = bool(
            valid_from or valid_until or sessions
        )

        if not schedule_started:
            return cleaned_data

        if not valid_from:
            self.add_error(
                "valid_from",
                "Select the first date of the schedule."
            )

        if not valid_until:
            self.add_error(
                "valid_until",
                "Select the last date of the schedule."
            )

        if valid_from and valid_until and valid_until < valid_from:
            self.add_error(
                "valid_until",
                "The last date cannot be before the first date."
            )

        if not sessions:
            self.add_error(
                "sessions_data",
                "Select at least one class date from the calendar."
            )
            return cleaned_data

        seen_dates = set()

        for index, session in enumerate(sessions):

            if not isinstance(session, dict):
                self.add_error(
                    "sessions_data",
                    "Invalid session entry."
                )
                continue

            session_date = session.get("date")
            start_time = session.get("start_time")
            end_time = session.get("end_time")

            try:
                parsed_date = date.fromisoformat(session_date)
            except (TypeError, ValueError):
                self.add_error(
                    "sessions_data",
                    f"Session {index + 1}: Invalid class date."
                )
                continue

            try:
                parsed_start = time.fromisoformat(start_time)
                parsed_end = time.fromisoformat(end_time)
            except (TypeError, ValueError):
                self.add_error(
                    "sessions_data",
                    f"Session {index + 1}: Enter valid start and end times."
                )
                continue

            if parsed_end <= parsed_start:
                self.add_error(
                    "sessions_data",
                    f"Session {index + 1}: End time must be later than start time."
                )

            if parsed_date in seen_dates:
                self.add_error(
                    "sessions_data",
                    f"Duplicate class date: {parsed_date}."
                )

            seen_dates.add(parsed_date)

            # Historical records remain visible even if the administrator
            # extends/restarts the active scheduling period. Apply the range
            # only to new sessions and sessions being moved to another date.
            session_id = session.get("id")
            is_historical = bool(
                session_id and session.get("status") in {
                    ClassSessionStatus.COMPLETED,
                    ClassSessionStatus.CANCELLED,
                    ClassSessionStatus.MISSED,
                }
            )
            if not is_historical:
                if valid_from and parsed_date < valid_from:
                    self.add_error(
                        "sessions_data",
                        f"Session {index + 1} is before the schedule start date."
                    )

                if valid_until and parsed_date > valid_until:
                    self.add_error(
                        "sessions_data",
                        f"Session {index + 1} is after the schedule end date."
                    )

        return cleaned_data


StudentSubjectTeacherFormSet = inlineformset_factory(
    Student,
    StudentSubjectTeacher,
    form=StudentSubjectTeacherForm,
    fields=[
        "subject",
        "teacher",
        "fee_per_session",
        "enrollment_advance_amount",
        "is_active",
    ],
    extra=1,
    can_delete=True
)
