from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.billing.models import (
    BillingCycle, BillingCycleStatus, FeeStatement, FeeStatementStatus,
)


class Command(BaseCommand):
    help = "Publish approved fee statements to parents when their configured date/time arrives."

    def handle(self, *args, **options):
        now = timezone.localtime()
        due = FeeStatement.objects.filter(
            status=FeeStatementStatus.APPROVED,
            billing_cycle__notification_date__lte=now.date(),
        ).filter(
            billing_cycle__notification_time__isnull=True,
        ) | FeeStatement.objects.filter(
            status=FeeStatementStatus.APPROVED,
            billing_cycle__notification_date__lte=now.date(),
            billing_cycle__notification_time__lte=now.time(),
        )
        count = 0
        for statement in due.select_related("billing_cycle"):
            with transaction.atomic():
                locked = FeeStatement.objects.select_for_update().get(pk=statement.pk)
                if locked.status != FeeStatementStatus.APPROVED:
                    continue
                locked.status = FeeStatementStatus.NOTIFIED
                locked.notified_at = timezone.now()
                locked.save(update_fields=["status", "notified_at", "updated_at"])
                BillingCycle.objects.filter(pk=locked.billing_cycle_id).update(
                    status=BillingCycleStatus.NOTIFIED
                )
                count += 1
        self.stdout.write(self.style.SUCCESS(f"Published {count} fee statement(s)."))
