
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError


class StudentGender(models.TextChoices):
    MALE = "MALE", "Male"
    FEMALE = "FEMALE", "Female"
    OTHER = "OTHER", "Other"


class Student(models.Model):

    student_code = models.CharField(
        max_length=30,
        unique=True,
        db_index=True
    )

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)

    date_of_birth = models.DateField()

    gender = models.CharField(
        max_length=10,
        choices=StudentGender.choices,
        blank=True
    )

    parent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="students"
    )

    phone_number = models.CharField(
        max_length=30,
        blank=True
    )

    address = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "students"
        ordering = ["first_name", "last_name"]
        verbose_name = "Student"
        verbose_name_plural = "Students"

    def clean(self):
        super().clean()

        if self.parent_id and self.parent.role != "PARENT":
            raise ValidationError({
                "parent": "Only users with the Parent role can be linked to a student."
            })

    def save(self, *args, **kwargs):
        self.student_code = self.student_code.strip().upper()
        self.first_name = self.first_name.strip()
        self.last_name = self.last_name.strip()
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student_code} - {self.first_name} {self.last_name}".strip()


class StudentSubjectTeacher(models.Model):
    student = models.ForeignKey(
        "students.Student",
        on_delete=models.CASCADE,
        related_name="academic_mappings"
    )
    subject = models.ForeignKey(
        "subjects.Subject",
        on_delete=models.PROTECT,
        related_name="student_mappings"
    )
    teacher = models.ForeignKey(
        "teachers.Teacher",
        on_delete=models.PROTECT,
        related_name="student_mappings"
    )


    fee_per_session = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    billing_threshold_sessions = models.PositiveSmallIntegerField(
        null=True,
        blank=True
    )

    enrollment_advance_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Advance amount received during enrollment."
    )


    is_active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "student_subject_teacher_mappings"
        ordering = ["subject__subject_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject"],
                name="unique_student_subject_mapping"
            )
        ]

    def clean(self):
        super().clean()

        if self.teacher_id and self.subject_id:
            from apps.teachers.models import TeacherSubject

            valid_mapping = TeacherSubject.objects.filter(
                teacher_id=self.teacher_id,
                subject_id=self.subject_id,
                is_active=True
            ).exists()

            if not valid_mapping:
                raise ValidationError({
                    "teacher": "This teacher is not assigned to the selected subject."
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student} - {self.subject} - {self.teacher}"
