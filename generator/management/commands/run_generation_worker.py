"""
Django management command acting as the DataForge background generation worker.
Processes one queued GenerationJob at a time.
"""

import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from generator.models import GenerationJob
from generator.services.jobs import execute_generation_job


class Command(BaseCommand):
    help = "Run the DataForge background dataset generation worker."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process currently queued jobs and exit (useful for testing).",
        )
        parser.add_argument(
            "--poll-interval",
            type=float,
            default=1.5,
            help="Seconds to sleep between queue checks when idle.",
        )

    def _process_next_job(self) -> bool:
        close_old_connections()
        queued = (
            GenerationJob.objects.filter(status="queued")
            .order_by("created_at")
            .first()
        )
        if not queued:
            return False

        claimed = GenerationJob.objects.filter(
            id=queued.id, status="queued"
        ).update(status="running", started_at=timezone.now())
        if not claimed:
            return False

        queued.refresh_from_db()
        self.stdout.write(
            self.style.NOTICE(
                f"Processing job {queued.id} ({queued.dataset_name}, {queued.total_rows:,} rows)..."
            )
        )
        execute_generation_job(queued)
        queued.refresh_from_db()
        self.stdout.write(
            self.style.SUCCESS(
                f"Finished job {queued.id} -> status={queued.status}"
            )
        )
        return True

    def handle(self, *args, **options) -> None:
        once = options["once"]
        poll_interval = options["poll_interval"]

        self.stdout.write(self.style.SUCCESS("DataForge generation worker started."))
        if once:
            while self._process_next_job():
                pass
            return

        try:
            while True:
                processed = self._process_next_job()
                if not processed:
                    time.sleep(poll_interval)
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING("Worker stopped by user."))
