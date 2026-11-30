"""Models for the subjects app (implemented in a later phase)."""

from django.db import models
from django.core.validators import MinLengthValidator


class Subject(models.Model):

    subject_code = models.CharField(
        max_length=30,
        unique=True,
        validators=[MinLengthValidator(2)],
        db_index=True,
    )

    subject_name = models.CharField(
        max_length=150,
        unique=True,
    )

    description = models.TextField(
        blank=True,
        null=True,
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
        db_table = "subjects"
        verbose_name = "Subject"
        verbose_name_plural = "Subjects"
        ordering = ["subject_name"]

    def save(self, *args, **kwargs):
        self.subject_code = self.subject_code.strip().upper()
        self.subject_name = self.subject_name.strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subject_code} - {self.subject_name}"
