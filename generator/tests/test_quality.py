import random

from django.test import TestCase
from faker import Faker

from generator.services.generation import generate_table_batches
from generator.services.quality import QualityTracker
from generator.services.relationships import ForeignKeyProvider


class DataQualityTests(TestCase):
    def test_quality_injection_preserves_primary_keys(self):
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

        self.assertGreater(len(rows), 500)  # duplicates added
        self.assertGreater(tracker.counts["missing_values"], 0)
        self.assertGreater(tracker.counts["numeric_outliers"], 0)
        self.assertGreater(tracker.counts["invalid_emails"], 0)
        self.assertTrue(all(r["pk_id"] is not None for r in rows))
