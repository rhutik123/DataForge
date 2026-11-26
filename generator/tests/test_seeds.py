import json

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from generator.models import GenerationJob, SavedSeed


class SeedLibraryTests(TestCase):
    def test_create_edit_delete_saved_seed(self):
        resp = self.client.post(
            reverse("generator:seed_create"),
            {"name": "Student Practice", "seed_value": "8452197", "description": "Edu dataset"},
        )
        self.assertEqual(resp.status_code, 302)
        seed_obj = SavedSeed.objects.get(seed_value=8452197)
        self.assertEqual(seed_obj.name, "Student Practice")

        # Duplicate seed value should not create a second record
        self.client.post(
            reverse("generator:seed_create"),
            {"name": "Dup Name", "seed_value": "8452197", "description": ""},
        )
        self.assertEqual(SavedSeed.objects.filter(seed_value=8452197).count(), 1)

        # Edit
        self.client.post(
            reverse("generator:seed_edit", args=[seed_obj.id]),
            {"name": "Updated Practice", "seed_value": "8452197", "description": "Updated"},
        )
        seed_obj.refresh_from_db()
        self.assertEqual(seed_obj.name, "Updated Practice")

        # Delete
        self.client.post(reverse("generator:seed_delete", args=[seed_obj.id]))
        self.assertEqual(SavedSeed.objects.count(), 0)

    def test_save_seed_from_job_and_reuse_in_smart_generation(self):
        job = GenerationJob.objects.create(
            dataset_name="Seeded Run",
            mode="smart",
            configuration={},
            seed=782193,
            status="completed",
            total_rows=10,
            table_count=1,
            column_count=4,
            output_format="csv",
        )
        self.client.post(
            reverse("generator:save_seed_from_job", args=[job.id]),
            {"name": "HR Analysis", "description": "From job"},
        )
        self.assertTrue(SavedSeed.objects.filter(seed_value=782193, source_job=job).exists())

        # Use saved seed in Smart Generation
        resp = self.client.post(
            reverse("generator:smart_generate"),
            {
                "action": "generate_direct",
                "template_key": "students",
                "dataset_name": "Reused Seed Test",
                "row_count": "20",
                "column_count": "5",
                "locale": "en_US",
                "output_format": "csv",
                "seed": "782193",
            },
        )
        self.assertEqual(resp.status_code, 302)
        new_job = GenerationJob.objects.get(dataset_name="Reused Seed Test")
        self.assertEqual(new_job.seed, 782193)

    def test_seed_reproducibility_across_custom_builder_and_relational(self):
        payload = {
            "dataset_name": "Builder Seed",
            "output_format": "csv",
            "locale": "en_US",
            "seed": 9918231,
            "tables": [
                {
                    "name": "tbl",
                    "row_count": 15,
                    "columns": [
                        {"name": "id", "type": "unique_id", "prefix": "T-", "is_primary_key": True},
                        {"name": "val", "type": "integer", "min_value": 1, "max_value": 1000},
                    ],
                }
            ],
        }
        self.client.post(
            reverse("generator:custom_builder"),
            {"action": "generate", "payload_json": json.dumps(payload)},
        )
        j1 = GenerationJob.objects.get(dataset_name="Builder Seed")
        self.assertEqual(j1.seed, 9918231)
        call_command("run_generation_worker", "--once")
        j1.refresh_from_db()
        self.assertEqual(j1.status, "completed")
