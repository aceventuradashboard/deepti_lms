
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.scheduling.models import (
    Timetable,
    ClassSession,
    ClassSessionStatus,
)


@transaction.atomic
def generate_class_sessions(days=30, from_date=None, timetable_id=None):
    """
    Automatically generate individual sessions from active recurring
    timetables.

    If timetable_id is provided, only that timetable is processed.
    Otherwise, all active timetables are processed.

    Existing sessions are never duplicated.
    Future SCHEDULED sessions are synchronized with timetable changes.
    Started and completed sessions are preserved.
    """

    start_date = from_date or timezone.localdate()
    end_date = start_date + timedelta(days=days - 1)

    timetables = Timetable.objects.select_related(
        "academic_mapping"
    )

    if timetable_id is not None:
        timetables = timetables.filter(pk=timetable_id)
    else:
        timetables = timetables.filter(
            is_active=True,
            academic_mapping__is_active=True,
        )

    created_count = 0
    existing_count = 0
    updated_count = 0
    cancelled_count = 0

    for timetable in timetables:

        future_sessions = ClassSession.objects.filter(
            timetable_slot__timetable=timetable,
            scheduled_date__gte=start_date,
            status=ClassSessionStatus.SCHEDULED,
        )

        # Cancel future sessions if the timetable or assignment
        # has been deactivated.
        if (
            not timetable.is_active
            or not timetable.academic_mapping.is_active
        ):
            cancelled_count += future_sessions.update(
                status=ClassSessionStatus.CANCELLED,
                cancellation_reason="Timetable or student assignment deactivated.",
            )
            continue

        # Cancel sessions belonging to inactive weekly slots.
        cancelled_count += future_sessions.filter(
            timetable_slot__is_active=False
        ).update(
            status=ClassSessionStatus.CANCELLED,
            cancellation_reason="Weekly timetable slot deactivated.",
        )

        # Cancel future sessions outside the timetable's validity period.
        invalid_sessions = future_sessions

        if timetable.valid_from:
            invalid_sessions = invalid_sessions.filter(
                scheduled_date__lt=timetable.valid_from
            )

            cancelled_count += invalid_sessions.update(
                status=ClassSessionStatus.CANCELLED,
                cancellation_reason="Timetable start date changed.",
            )

        if timetable.valid_until:
            cancelled_count += future_sessions.filter(
                scheduled_date__gt=timetable.valid_until
            ).update(
                status=ClassSessionStatus.CANCELLED,
                cancellation_reason="Timetable validity period ended.",
            )

        slots = timetable.weekly_slots.filter(
            is_active=True
        )

        for slot in slots:

            current_date = start_date

            while current_date <= end_date:

                if current_date.weekday() == slot.day_of_week:

                    if current_date < timetable.valid_from:
                        current_date += timedelta(days=1)
                        continue

                    if (
                        timetable.valid_until
                        and current_date > timetable.valid_until
                    ):
                        current_date += timedelta(days=1)
                        continue

                    defaults = {
                        "start_time": slot.start_time,
                        "end_time": slot.end_time,
                        "duration_minutes": slot.duration_minutes,
                        #"meeting_link": timetable.meeting_link,
                    }

                    session, created = ClassSession.objects.get_or_create(
                        timetable_slot=slot,
                        scheduled_date=current_date,
                        defaults={
                            **defaults,
                            "status": ClassSessionStatus.SCHEDULED,
                        },
                    )

                    if created:
                        created_count += 1

                    else:
                        existing_count += 1

                        # Update only future sessions that have not started.
                        if session.status == ClassSessionStatus.SCHEDULED:
                            changed = False

                            for field, value in defaults.items():
                                if getattr(session, field) != value:
                                    setattr(session, field, value)
                                    changed = True

                            if changed:
                                session.save(
                                    update_fields=[
                                        *defaults.keys(),
                                        "updated_at",
                                    ]
                                )
                                updated_count += 1

                current_date += timedelta(days=1)

    return {
        "created": created_count,
        "existing": existing_count,
        "updated": updated_count,
        "cancelled": cancelled_count,
        "from_date": start_date,
        "to_date": end_date,
    }
