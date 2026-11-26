"""
Django management command acting as the DataForge background generation worker.
Processes one queued GenerationJob at a time, writes heartbeat status,
recovers interrupted jobs on startup, and honours graceful shutdown signals.
"""

import os
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from generator.models import GenerationJob
from generator.services.jobs import cleanup_abandoned_uploads, execute_generation_job
from generator.services.worker_health import (
    HEARTBEAT_FILE,
    WORKER_PID_FILE,
    ensure_logs_dir,
    is_pid_alive,
    is_shutdown_requested,
    recover_interrupted_jobs,
    write_heartbeat,
)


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

    def _acquire_pid_lock(self) -> bool:
        ensure_logs_dir()
        if WORKER_PID_FILE.exists():
            try:
                existing_pid = int(WORKER_PID_FILE.read_text(encoding="utf-8").strip())
                if existing_pid != os.getpid() and is_pid_alive(existing_pid):
                    return False
            except Exception:
                pass
        WORKER_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        return True

    def _release_pid_lock(self) -> None:
        try:
            if WORKER_PID_FILE.exists():
                pid = int(WORKER_PID_FILE.read_text(encoding="utf-8").strip())
                if pid == os.getpid():
                    WORKER_PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            HEARTBEAT_FILE.unlink(missing_ok=True)
        except Exception:
            pass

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
        write_heartbeat("running", current_job_id=str(queued.id))
        execute_generation_job(queued)
        queued.refresh_from_db()
        write_heartbeat("ready")
        self.stdout.write(
            self.style.SUCCESS(
                f"Finished job {queued.id} -> status={queued.status}"
            )
        )
        return True

    def handle(self, *args, **options) -> None:
        once = options["once"]
        poll_interval = options["poll_interval"]

        if once:
            self.stdout.write(self.style.SUCCESS("DataForge generation worker started (--once)."))
            while self._process_next_job():
                pass
            return

        if not self._acquire_pid_lock():
            self.stdout.write(
                self.style.WARNING("Another DataForge generation worker is already running. Exiting.")
            )
            return

        try:
            recovered = recover_interrupted_jobs()
            if any(recovered.values()):
                self.stdout.write(
                    self.style.WARNING(f"Recovered interrupted jobs: {recovered}")
                )
            cleanup_abandoned_uploads()
            write_heartbeat("ready")
            self.stdout.write(self.style.SUCCESS("DataForge generation worker started."))

            while not is_shutdown_requested():
                write_heartbeat("ready")
                processed = self._process_next_job()
                if not processed:
                    time.sleep(poll_interval)
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING("Worker stopped by user."))
        except Exception as exc:
            write_heartbeat("error", error=str(exc))
            raise
        finally:
            self._release_pid_lock()
            self.stdout.write(self.style.NOTICE("DataForge generation worker exited cleanly."))
