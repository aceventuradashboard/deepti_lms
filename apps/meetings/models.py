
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
