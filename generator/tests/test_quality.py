import random

from django.test import TestCase
from faker import Faker

from generator.services.generation import generate_table_batches
from generator.services.quality import QualityTracker
from generator.services.relationships import ForeignKeyProvider


class DataQualityTests(TestCase):
    def test_duplicate_injection_preserves_exact_row_count_and_unique_pks(self):
        table_cfg = {
            "name": "dirty_tbl",
            "row_count": 500,
            "columns": [
                {"name": "pk_id", "type": "unique_id", "prefix": "PK-", "is_primary_key": True, "unique": True},
                {"name": "amount", "type": "decimal", "min_value": 10.0, "max_value": 100.0, "decimal_places": 2},
                {"name": "email", "type": "email"},
            ],
        }
        quality_cfg = {
            "missing_pct": 10.0,
            "duplicate_pct": 5.0,
            "duplicate_mode": "business",
            "outlier_pct": 5.0,
            "invalid_email_pct": 10.0,
            "allow_corrupt_keys": False,
        }
        rng = random.Random(55)
        faker = Faker("en_US")
        faker.seed_instance(55)
        tracker = QualityTracker(quality_cfg)

        rows = []
        for batch in generate_table_batches(
            table_cfg=table_cfg,
            batch_size=500,
            rng=rng,
            faker=faker,
            fk_provider=ForeignKeyProvider(),
            quality_cfg=quality_cfg,
            tracker=tracker,
        ):
            rows.extend(batch)

        # Exact requested row count preserved!
        self.assertEqual(len(rows), 500)
        # Primary keys remain unique and non-null
        pks = [r["pk_id"] for r in rows]
        self.assertEqual(len(set(pks)), 500)
        self.assertTrue(all(pk is not None for pk in pks))
        self.assertGreater(tracker.counts["duplicate_rows"], 0)
        self.assertGreater(tracker.counts["missing_values"], 0)
        self.assertGreater(tracker.counts["numeric_outliers"], 0)
        self.assertGreater(tracker.counts["invalid_emails"], 0)

    def test_clean_dataset_with_nullable_columns_has_zero_missing_values(self):
        table_cfg = {
            "name": "clean_tbl",
            "row_count": 200,
            "columns": [
                {"name": "id", "type": "unique_id", "prefix": "C-", "is_primary_key": True},
                {"name": "city", "type": "text", "text_kind": "city", "nullable": True},
                {"name": "score", "type": "integer", "min_value": 1, "max_value": 100, "nullable": True},
            ],
        }
        rng = random.Random(12)
        faker = Faker("en_US")
        faker.seed_instance(12)
        rows = []
        for batch in generate_table_batches(
            table_cfg=table_cfg,
            batch_size=200,
            rng=rng,
            faker=faker,
            fk_provider=ForeignKeyProvider(),
            quality_cfg={},
            tracker=QualityTracker({}),
        ):
            rows.extend(batch)

        self.assertEqual(len(rows), 200)
        self.assertTrue(all(r["city"] is not None for r in rows))
        self.assertTrue(all(r["score"] is not None for r in rows))
