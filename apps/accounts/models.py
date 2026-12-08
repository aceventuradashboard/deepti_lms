from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.conf import settings
from .managers import UserManager


class UserRole(models.TextChoices):
    """The only three roles in the system. There is no Student role."""

    ADMIN = "ADMIN", "Admin"
    TEACHER = "TEACHER", "Teacher"
    PARENT = "PARENT", "Parent"


class User(AbstractBaseUser, PermissionsMixin):
    """
    Custom user model (table: users).

    Students never log in: a student is a profile linked to a Parent user,
    and the child uses the Parent's login.
    """

    email = models.EmailField("email address", unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=30, blank=True)
    role = models.CharField(max_length=10, choices=UserRole.choices, db_index=True)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(
        default=False, help_text="Allows access to the Django admin site."
    )
    date_joined = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name"]

    class Meta:
        db_table = "users"
        ordering = ["first_name", "last_name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=UserRole.values),
                name="users_role_valid",
            ),
        ]

    def __str__(self):
        return self.get_full_name() or self.email

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def get_short_name(self):
        return self.first_name

    @property
    def is_admin_role(self):
        return self.role == UserRole.ADMIN

    @property
    def is_teacher_role(self):
        return self.role == UserRole.TEACHER

    @property
    def is_parent_role(self):
        return self.role == UserRole.PARENT


class ParentConsent(models.Model):
    """Versioned, auditable parental consent record for a student profile."""
    parent = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="student_consents",
    )
    student = models.ForeignKey(
        "students.Student", on_delete=models.PROTECT,
        related_name="parent_consents",
    )
    privacy_notice_version = models.CharField(max_length=30)
    consent_granted = models.BooleanField(default=False)
    guardian_relationship = models.CharField(max_length=80, blank=True)
    verification_method = models.CharField(max_length=120, blank=True)
    class_recording_consent = models.BooleanField(default=False)
    promotional_media_consent = models.BooleanField(default=False)
    third_party_optional_consent = models.BooleanField(default=False)
    granted_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "parent_consents"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["parent", "student", "privacy_notice_version"], name="parent_cons_parent__idx")]

    def __str__(self):
        return f"Consent: {self.parent} / {self.student} / {self.privacy_notice_version}"
