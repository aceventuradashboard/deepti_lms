
from django.db import models
from django.core.exceptions import ValidationError
from django.conf import settings

class WeekDay(models.IntegerChoices):
    MONDAY = 0, "Monday"
    TUESDAY = 1, "Tuesday"
    WEDNESDAY = 2, "Wednesday"
    THURSDAY = 3, "Thursday"
    FRIDAY = 4, "Friday"
    SATURDAY = 5, "Saturday"
    SUNDAY = 6, "Sunday"


class ClassSessionStatus(models.TextChoices):
    SCHEDULED = "SCHEDULED", "Scheduled"
    STARTED = "STARTED", "Started"
    COMPLETED = "COMPLETED", "Completed"
    CANCELLED = "CANCELLED", "Cancelled"
    MISSED = "MISSED", "Missed"


class Timetable(models.Model):
    """
    Recurring schedule for one student-subject-teacher assignment.
    """

    academic_mapping = models.OneToOneField(
        "students.StudentSubjectTeacher",
        on_delete=models.CASCADE,
        related_name="timetable"
    )

    #meeting_link = models.URLField(max_length=500)

    timezone = models.CharField(
        max_length=50,
        default="Asia/Kolkata"
    )

    valid_from = models.DateField()
    valid_until = models.DateField(
        null=True,
        blank=True
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "class_timetables"
        ordering = ["valid_from"]

    def clean(self):
        super().clean()

        if self.valid_until and self.valid_until < self.valid_from:
            raise ValidationError({
                "valid_until": "End date cannot be before the start date."
            })

        if self.academic_mapping_id and not self.academic_mapping.is_active:
            raise ValidationError({
                "academic_mapping": "Cannot schedule an inactive student-subject assignment."
            })

    def __str__(self):
        return (
            f"{self.academic_mapping.student} - "
            f"{self.academic_mapping.subject}"
        )


class TimetableSlot(models.Model):
    """
    A recurring weekly day and time within a timetable.
    Example: Friday, 12:00 PM to 1:00 PM.
    """

    timetable = models.ForeignKey(
        Timetable,
        on_delete=models.CASCADE,
        related_name="weekly_slots"
    )

    day_of_week = models.PositiveSmallIntegerField(
        choices=WeekDay.choices
    )

    start_time = models.TimeField()
    end_time = models.TimeField()

    duration_minutes = models.PositiveSmallIntegerField(
        editable=False
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "timetable_slots"
        ordering = ["day_of_week", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["timetable", "day_of_week"],
                name="unique_timetable_weekday"
            )
        ]

    def clean(self):
        super().clean()

        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                raise ValidationError({
                    "end_time": "End time must be later than start time."
                })

    def save(self, *args, **kwargs):
        self.full_clean()

        start_minutes = (
            self.start_time.hour * 60 +
            self.start_time.minute
        )
        end_minutes = (
            self.end_time.hour * 60 +
            self.end_time.minute
        )

        self.duration_minutes = end_minutes - start_minutes

        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.timetable} - "
            f"{self.get_day_of_week_display()} "
            f"{self.start_time}–{self.end_time}"
        )


class ClassSession(models.Model):
    """
    One actual lecture generated from a recurring timetable slot.
    """

    timetable_slot = models.ForeignKey(
        TimetableSlot,
        on_delete=models.PROTECT,
        related_name="sessions"
    )

    scheduled_date = models.DateField()

    start_time = models.TimeField()
    end_time = models.TimeField()

    duration_minutes = models.PositiveSmallIntegerField()

    #meeting_link = models.URLField(max_length=500)

    status = models.CharField(
        max_length=20,
        choices=ClassSessionStatus.choices,
        default=ClassSessionStatus.SCHEDULED
    )

    started_at = models.DateTimeField(
        null=True,
        blank=True
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    # A separate physical LiveKit room is allocated to each scheduled session.
    # TeacherRoom remains the permanent teacher-level room configuration.
    livekit_room_name = models.CharField(
        max_length=180,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )

    cancellation_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "class_sessions"
        ordering = ["scheduled_date", "start_time"]
        constraints = [
            models.UniqueConstraint(
                fields=["timetable_slot", "scheduled_date"],
                name="unique_slot_session_date"
            )
        ]

    def clean(self):
        super().clean()

        if self.start_time and self.end_time:
            if self.end_time <= self.start_time:
                raise ValidationError({
                    "end_time": "End time must be later than start time."
                })

        if self.scheduled_date and self.timetable_slot_id:
            if self.scheduled_date.weekday() != self.timetable_slot.day_of_week:
                raise ValidationError({
                    "scheduled_date": "The date does not match the timetable weekday."
                })

    def __str__(self):
        return (
            f"{self.timetable_slot.timetable.academic_mapping.student} - "
            f"{self.scheduled_date}"
        )

    # Cancellation audit details
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_class_sessions",
    )

    cancelled_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    # Admin restoration details
    reinstated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reinstated_class_sessions",
    )

    reinstated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    reinstatement_note = models.TextField(
        blank=True,
    )