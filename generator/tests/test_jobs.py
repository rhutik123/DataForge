import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from generator.models import GenerationJob
from generator.services.schema import build_smart_schema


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
