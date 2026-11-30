
from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError


class AttendanceStatus(models.TextChoices):
    PRESENT = "PRESENT", "Present"
    ABSENT = "ABSENT", "Absent"


class SessionAttendance(models.Model):
    """
    Attendance confirmation for an individual class session.
    One attendance record per session.
    """

    session = models.OneToOneField(
        "scheduling.ClassSession",
        on_delete=models.PROTECT,
        related_name="attendance"
    )

    status = models.CharField(
        max_length=10,
        choices=AttendanceStatus.choices
    )

    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="marked_attendance"
    )

    marked_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    notes = models.TextField(blank=True)

    class Meta:
        db_table = "session_attendance"
        ordering = ["-marked_at"]
        verbose_name = "Session Attendance"
        verbose_name_plural = "Session Attendance"

    def clean(self):
        super().clean()

        if self.marked_by_id and self.marked_by.role != "TEACHER":
            raise ValidationError({
                "marked_by": "Only a teacher can mark attendance."
            })

    def __str__(self):
        return (
            f"{self.session} - "
            f"{self.get_status_display()}"
        )
class SessionRemark(models.Model):

    session = models.OneToOneField(
        "scheduling.ClassSession",
        on_delete=models.CASCADE,
        related_name="teacher_remark"
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="session_remarks"
    )

    learning_summary = models.TextField()
    strengths = models.TextField(blank=True)
    areas_to_improve = models.TextField(blank=True)
    homework = models.TextField(blank=True)
    next_session_plan = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "session_remarks"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Remark - {self.session}"

class SessionNote(models.Model):

    session = models.ForeignKey(
        "scheduling.ClassSession",
        on_delete=models.CASCADE,
        related_name="uploaded_notes"
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_session_notes"
    )

    description = models.CharField(
        max_length=255
    )

    file = models.FileField(
        upload_to="session_notes/%Y/%m/"
    )

    uploaded_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        db_table = "session_notes"
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.description} - {self.session}"