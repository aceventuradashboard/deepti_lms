
from django.conf import settings
from django.db import models


class TeacherRoom(models.Model):
    """
    Stores one dedicated LiveKit classroom for each teacher.
    """

    teacher = models.OneToOneField(
        "teachers.Teacher",
        on_delete=models.PROTECT,
        related_name="livekit_room",
    )

    room_name = models.CharField(
        max_length=150,
        unique=True,
        db_index=True,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_livekit_rooms",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "teacher_livekit_rooms"
        ordering = ["teacher__user__first_name"]

        verbose_name = "Teacher LiveKit Room"
        verbose_name_plural = "Teacher LiveKit Rooms"

    def __str__(self):
        return f"{self.teacher} - {self.room_name}"


class SessionParticipantLog(models.Model):
    """A single participant connection interval within a class session.

    Rejoining creates a new row so that every connection interval is retained.
    """

    class ParticipantRole(models.TextChoices):
        TEACHER = "TEACHER", "Teacher"
        STUDENT = "STUDENT", "Student"
        ADMIN = "ADMIN", "Admin"

    session = models.ForeignKey(
        "scheduling.ClassSession",
        on_delete=models.PROTECT,
        related_name="participant_logs",
    )
    participant_identity = models.CharField(max_length=180, db_index=True)
    participant_name = models.CharField(max_length=180, blank=True)
    participant_role = models.CharField(max_length=12, choices=ParticipantRole.choices)
    joined_at = models.DateTimeField()
    left_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "session_participant_logs"
        ordering = ["joined_at"]
        indexes = [
            models.Index(fields=["session", "participant_role", "joined_at"]),
            models.Index(fields=["session", "participant_identity", "left_at"]),
        ]

    def close(self, at=None):
        from django.utils import timezone
        at = at or timezone.now()
        if self.left_at is None:
            self.left_at = at
            self.duration_seconds = max(0, int((at - self.joined_at).total_seconds()))
            self.save(update_fields=["left_at", "duration_seconds"])


class LiveKitWebhookReceipt(models.Model):
    """Idempotency record for verified LiveKit webhook deliveries."""

    event_id = models.CharField(max_length=128, unique=True)
    event_type = models.CharField(max_length=80)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "livekit_webhook_receipts"
        ordering = ["-received_at"]
        indexes = [
            models.Index(fields=["event_type", "received_at"], name="livekit_webhook_event_idx"),
        ]

    def __str__(self):
        return f"{self.event_type}: {self.event_id}"
