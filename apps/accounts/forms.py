
from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from .models import User, UserRole
from apps.teachers.models import Teacher


class EmailAuthenticationForm(AuthenticationForm):
    """Login form that uses the email address as the username."""

    username = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={
            "autofocus": True,
            "autocomplete": "email",
            "class": "form-control",
            "placeholder": "you@example.com",
        }),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={
            "autocomplete": "current-password",
            "class": "form-control",
            "placeholder": "Your password",
        }),
    )
    error_messages = {
        "invalid_login": "Please enter a correct email address and password.",
        "inactive": "This account is inactive.",
    }


def teacher_profile_values(form):
    return {
        "qualification": form.cleaned_data.get("qualification", ""),
        "specialization": form.cleaned_data.get("specialization", ""),
        "experience_years": form.cleaned_data.get("experience_years") or 0,
        "bio": form.cleaned_data.get("bio", ""),
    }


class UserCreateForm(forms.ModelForm):
    # Explicit form-level limits keep the Create User UI and backend validation
    # aligned without changing the existing database schema.
    first_name = forms.CharField(
        max_length=50,
        widget=forms.TextInput(attrs={"class": "form-control", "maxlength": "50"}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=50,
        widget=forms.TextInput(attrs={"class": "form-control", "maxlength": "50"}),
    )
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(attrs={"class": "form-control", "maxlength": "254"}),
    )
    phone_number = forms.CharField(
        required=False,
        max_length=15,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "maxlength": "15",
            "inputmode": "tel",
        }),
    )

    qualification = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Example: M.Sc. Mathematics",
        }),
    )
    specialization = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Example: Mathematics",
        }),
    )
    experience_years = forms.IntegerField(
        required=False,
        initial=0,
        min_value=0,
        max_value=60,
        widget=forms.NumberInput(attrs={
            "class": "form-control",
            "min": "0",
            "max": "60",
        }),
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 4,
            "placeholder": "Enter teacher description",
        }),
    )

    password = forms.CharField(
        label="Temporary password",
        max_length=128,
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "maxlength": "128",
            "autocomplete": "new-password",
        }),
        help_text="The user can change this after signing in.",
    )
    confirm_password = forms.CharField(
        label="Confirm password",
        max_length=128,
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "maxlength": "128",
            "autocomplete": "new-password",
        }),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "role",
            "is_active",
        )
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone_number": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email already exists."
            )

        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        confirm = cleaned.get("confirm_password")

        if password and confirm and password != confirm:
            self.add_error("confirm_password", "The passwords do not match.")

        if password:
            try:
                validate_password(password)
            except forms.ValidationError as exc:
                self.add_error("password", exc)

        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.strip().lower()
        user.set_password(self.cleaned_data["password"])
        user.is_staff = user.role == UserRole.ADMIN

        if commit:
            user.save()

        return user


class UserUpdateForm(forms.ModelForm):
    qualification = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Example: M.Sc. Mathematics",
        }),
    )
    specialization = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Example: Mathematics",
        }),
    )
    experience_years = forms.IntegerField(
        required=False,
        initial=0,
        min_value=0,
        max_value=60,
        widget=forms.NumberInput(attrs={
            "class": "form-control",
            "min": "0",
            "max": "60",
        }),
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 4,
            "placeholder": "Enter teacher description",
        }),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "role",
            "is_active",
        )
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone_number": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            teacher = Teacher.objects.filter(user=self.instance).first()

            if teacher:
                self.fields["qualification"].initial = teacher.qualification
                self.fields["specialization"].initial = teacher.specialization
                self.fields["experience_years"].initial = teacher.experience_years
                self.fields["bio"].initial = teacher.bio

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        qs = User.objects.filter(
            email__iexact=email
        ).exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError(
                "Another account already uses this email."
            )

        return email

    def clean(self):
        cleaned = super().clean()
        selected_role = cleaned.get("role")

        if (
            self.instance
            and self.instance.pk
            and selected_role != UserRole.TEACHER
            and Teacher.objects.filter(user=self.instance).exists()
        ):
            self.add_error(
                "role",
                "This account has a teacher profile. Remove or reassign its "
                "teacher-related records before changing its role.",
            )

        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.strip().lower()
        user.is_staff = user.role == UserRole.ADMIN

        if commit:
            user.save()

            if user.role == UserRole.TEACHER:
                Teacher.objects.update_or_create(
                    user=user,
                    defaults=teacher_profile_values(self),
                )

        return user
