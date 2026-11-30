
from django.core.management.base import BaseCommand

from apps.scheduling.services.session_generator import (
    generate_class_sessions,
)


class Command(BaseCommand):

    help = "Generate upcoming class sessions from recurring timetables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=30,
            help="Number of days to generate sessions for.",
        )

    def handle(self, *args, **options):

        days = options["days"]

        if days < 1:
            self.stderr.write("Days must be at least 1.")
            return

        result = generate_class_sessions(days=days)

        self.stdout.write(
            self.style.SUCCESS(
                f"Session generation completed. "
                f"Created: {result['created']}, "
                f"Already existing: {result['existing']}, "
                f"Period: {result['from_date']} to {result['to_date']}"
            )
        )
