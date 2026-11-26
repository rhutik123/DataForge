import random
from datetime import date

from django.test import TestCase
from faker import Faker

from generator.services.generation import generate_table_batches
from generator.services.quality import QualityTracker
from generator.services.relationships import ForeignKeyProvider


class GenerationEngineTests(TestCase):
    def _run_gen(self, table_cfg, seed, batch_size=50):
        rng = random.Random(seed)
        faker = Faker("en_US")
        faker.seed_instance(seed)
        fk_provider = ForeignKeyProvider()
        tracker = QualityTracker({})
        rows = []
        for batch in generate_table_batches(
            table_cfg=table_cfg,
            batch_size=batch_size,
            rng=rng,
            faker=faker,
            fk_provider=fk_provider,
            quality_cfg={},
            tracker=tracker,
        ):
            rows.extend(batch)
        return rows

    def test_exact_rows_and_columns_and_ranges(self):
        table_cfg = {
            "name": "test_tbl",
            "row_count": 120,
            "columns": [
                {"name": "uid", "type": "unique_id", "prefix": "USR-", "is_primary_key": True, "unique": True},
                {"name": "age", "type": "integer", "min_value": 18, "max_value": 65, "distribution": "normal"},
                {"name": "tier", "type": "categorical", "categories": ["Gold", "Silver", "Bronze"]},
                {"name": "joined", "type": "date", "start_date": "2024-01-01", "end_date": "2024-12-31"},
            ],
        }
        rows = self._run_gen(table_cfg, seed=42)
        self.assertEqual(len(rows), 120)
        self.assertEqual(len(rows[0].keys()), 4)

        uids = [r["uid"] for r in rows]
        self.assertEqual(len(set(uids)), 120)
        self.assertTrue(all(u.startswith("USR-") for u in uids))

        for r in rows:
            self.assertGreaterEqual(r["age"], 18)
            self.assertLessEqual(r["age"], 65)
            self.assertIn(r["tier"], ["Gold", "Silver", "Bronze"])
            d = date.fromisoformat(r["joined"])
            self.assertGreaterEqual(d, date(2024, 1, 1))
            self.assertLessEqual(d, date(2024, 12, 31))

    def test_seed_reproducibility_and_variation(self):
        table_cfg = {
            "name": "repro",
            "row_count": 30,
            "columns": [
                {"name": "id", "type": "unique_id", "prefix": "R-"},
                {"name": "score", "type": "decimal", "min_value": 0.0, "max_value": 100.0, "decimal_places": 2},
                {"name": "city", "type": "text", "text_kind": "city"},
            ],
        }
        run_a = self._run_gen(table_cfg, seed=12345)
        run_b = self._run_gen(table_cfg, seed=12345)
        run_c = self._run_gen(table_cfg, seed=99999)

        self.assertEqual(run_a, run_b)
        self.assertNotEqual(run_a, run_c)
