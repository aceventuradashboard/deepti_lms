
from django import forms

from apps.subjects.models import Subject
from .models import Teacher


class TeacherForm(forms.ModelForm):

    subjects = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.filter(
            is_active=True
        ).order_by("subject_name"),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Assign Subjects",
        help_text="Select one or more subjects for this teacher."
    )

    class Meta:
        model = Teacher
        fields = [
            "qualification",
            "specialization",
            "experience_years",
            "bio",
            "is_active",
        ]

        widgets = {
            "qualification": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Example: M.Sc. Mathematics",
            }),
            "specialization": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Example: Mathematics",
            }),
            "experience_years": forms.NumberInput(attrs={
                "class": "form-control",
                "min": "0",
                "max": "60",
            }),
            "bio": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Enter teacher description",
            }),
            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            self.fields["subjects"].initial = Subject.objects.filter(
                teacher_mappings__teacher=self.instance,
                teacher_mappings__is_active=True,
            )
