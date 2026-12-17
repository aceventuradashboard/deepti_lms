"""Models for the subjects app (implemented in a later phase)."""

from django.db import models
import re


class Subject(models.Model):

    subject_code = models.CharField(
        max_length=30,
        unique=True,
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
        self.subject_name = self.subject_name.strip()

        # Generate the code only for new records (or legacy blank values).
        # Existing subject codes are preserved when editing a subject.
        if not self.subject_code:
            highest_number = 0
            existing_codes = Subject.objects.filter(
                subject_code__startswith="SUB"
            ).values_list("subject_code", flat=True)
            for existing_code in existing_codes:
                match = re.fullmatch(r"SUB(\d+)", existing_code or "")
                if match:
                    highest_number = max(highest_number, int(match.group(1)))

            next_number = highest_number + 1
            candidate = f"SUB{next_number:04d}"
            while Subject.objects.filter(subject_code=candidate).exists():
                next_number += 1
                candidate = f"SUB{next_number:04d}"
            self.subject_code = candidate
        else:
            self.subject_code = self.subject_code.strip().upper()

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.subject_code} - {self.subject_name}"
