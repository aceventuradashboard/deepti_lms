
from django import forms
from .models import Subject


class SubjectForm(forms.ModelForm):

    class Meta:
        model = Subject
        fields = [
            "subject_name",
            "description",
            "is_active",
        ]

        widgets = {

            "subject_name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter subject name",
            }),

            "description": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Enter subject description",
            }),

            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input",
            }),
        }


    def clean_subject_name(self):
        name = self.cleaned_data["subject_name"].strip()

        qs = Subject.objects.filter(
            subject_name__iexact=name
        )

        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError(
                "This subject name already exists."
            )

        return name

