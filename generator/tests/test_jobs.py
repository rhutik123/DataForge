import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.http import Http404
from django.test import TestCase
from django.urls import reverse

from generator.models import GenerationJob
from generator.services.schema import build_smart_schema
from generator.services.worker_health import get_worker_status, recover_interrupted_jobs
from generator.views import _safe_media_path


class JobLifecycleTests(TestCase):
    def test_queue_worker_complete_and_download(self):
        cfg = build_smart_schema("students", "Worker Test", row_count=50, column_count=6)
        job = GenerationJob.objects.create(
            dataset_name="Worker Test",
            mode="smart",
            configuration=cfg,
            seed=101,
            status="queued",
            total_rows=50,
            table_count=1,
            column_count=6,
            output_format="csv",
        )
        call_command("run_generation_worker", "--once")
        job.refresh_from_db()
        self.assertEqual(job.status, "completed")
        self.assertEqual(job.processed_rows, 50)
        self.assertEqual(job.progress_percentage, 100.0)

        resp = self.client.get(reverse("generator:job_download", args=[job.id]))
        self.assertEqual(resp.status_code, 200)
        resp.close()

        shutil.rmtree(Path(settings.DATAFORGE_GENERATED_DIR) / str(job.id), ignore_errors=True)

    def test_job_cancellation(self):
        cfg = build_smart_schema("students", "Cancel Test", row_count=50, column_count=4)
        job = GenerationJob.objects.create(
            dataset_name="Cancel Test",
            mode="smart",
            configuration=cfg,
            seed=202,
            status="queued",
            total_rows=50,
            table_count=1,
            column_count=4,
            output_format="csv",
        )
        resp = self.client.post(reverse("generator:job_cancel", args=[job.id]))
        self.assertEqual(resp.status_code, 302)
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")

    def test_cannot_delete_running_job_and_interrupted_recovery(self):
        cfg = build_smart_schema("students", "Running Test", row_count=50, column_count=4)
        job = GenerationJob.objects.create(
            dataset_name="Running Test",
            mode="smart",
            configuration=cfg,
            seed=303,
            status="running",
            total_rows=50,
            table_count=1,
            column_count=4,
            output_format="csv",
        )
        resp = self.client.post(reverse("generator:job_delete", args=[job.id]))
        self.assertEqual(resp.status_code, 302)
        job.refresh_from_db()
        # Still exists and cancellation was requested instead of destructive delete
        self.assertTrue(job.cancel_requested)

        # Simulate recovery after crash when cancel_requested is False
        job.cancel_requested = False
        job.save(update_fields=["cancel_requested"])
        stats = recover_interrupted_jobs()
        self.assertEqual(stats["requeued"], 1)
        job.refresh_from_db()
        self.assertEqual(job.status, "queued")

    def test_path_traversal_rejected(self):
        with self.assertRaises(Http404):
            _safe_media_path("../db.sqlite3")
        with self.assertRaises(Http404):
            _safe_media_path("../../manage.py")

    def test_worker_status_endpoint(self):
        status = get_worker_status()
        self.assertIn(status["status"], ("online", "starting", "offline", "error"))
        resp = self.client.get(reverse("generator:worker_status_api"))
        self.assertEqual(resp.status_code, 200)

    def test_stale_pid_not_treated_as_live_and_stop_cleans_stale_files(self):
        from generator.services.worker_health import (
            LOGS_DIR,
            SERVER_PID_FILE,
            WORKER_PID_FILE,
            is_pid_alive,
        )
        import stop_dataforge

        self.assertFalse(is_pid_alive(99999999))
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        WORKER_PID_FILE.write_text("99999999", encoding="utf-8")
        SERVER_PID_FILE.write_text("99999998", encoding="utf-8")
        try:
            rc = stop_dataforge.main()
            self.assertEqual(rc, 0)
            self.assertFalse(WORKER_PID_FILE.exists())
            self.assertFalse(SERVER_PID_FILE.exists())
        finally:
            WORKER_PID_FILE.unlink(missing_ok=True)
            SERVER_PID_FILE.unlink(missing_ok=True)
