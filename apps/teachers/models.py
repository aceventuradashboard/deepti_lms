
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator


class Teacher(models.Model):
    """
    Teacher profile linked to the central User account.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="teacher_profile",
    )

    qualification = models.CharField(
        max_length=200,
        blank=True,
    )

    specialization = models.CharField(
        max_length=200,
        blank=True,
    )

    experience_years = models.PositiveSmallIntegerField(
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(60),
        ],
    )

    bio = models.TextField(
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "teachers"
        verbose_name = "Teacher"
        verbose_name_plural = "Teachers"
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self):
        return self.user.get_full_name() or self.user.email


class TeacherSubject(models.Model):
    """
    Maps teachers to subjects.

    One teacher can teach multiple subjects.
    One subject can have multiple teachers.
    """

    teacher = models.ForeignKey(
        Teacher,
        on_delete=models.PROTECT,
        related_name="subject_mappings",
    )

    subject = models.ForeignKey(
        "subjects.Subject",
        on_delete=models.PROTECT,
        related_name="teacher_mappings",
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    assigned_at = models.DateTimeField(
        auto_now_add=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "teacher_subject_mappings"

        verbose_name = "Teacher Subject Mapping"
        verbose_name_plural = "Teacher Subject Mappings"

        ordering = ["teacher__user__first_name"]

        constraints = [
            models.UniqueConstraint(
                fields=["teacher", "subject"],
                name="unique_teacher_subject_mapping",
            )
        ]

    def __str__(self):
        return (
            f"{self.teacher} - {self.subject.subject_name}"
        )
