import random

from django.test import TestCase
from faker import Faker

from generator.services.generation import generate_table_batches
from generator.services.quality import QualityTracker
from generator.services.relationships import ForeignKeyProvider
from generator.services.schema import RELATIONAL_PRESETS
from generator.services.validation import validate_configuration


class RelationshipTests(TestCase):
    def test_one_to_many_and_many_to_many_referential_integrity(self):
        preset = RELATIONAL_PRESETS["ecommerce_db"]
        cfg = validate_configuration({
            "dataset_name": "Rel Test",
            "output_format": "sqlite",
            "tables": preset["tables"],
        })
        rng = random.Random(77)
        faker = Faker("en_US")
        faker.seed_instance(77)
        fk_provider = ForeignKeyProvider()
        tracker = QualityTracker({})

        fk_targets = {}
        for t in cfg["tables"]:
            for c in t["columns"]:
                if c["type"] == "foreign_key":
                    fk_targets.setdefault(c["ref_table"], set()).add(c["ref_column"])

        table_data = {}
        for t in cfg["tables"]:
            rows = []
            for batch in generate_table_batches(
                table_cfg=t,
                batch_size=200,
                rng=rng,
                faker=faker,
                fk_provider=fk_provider,
                quality_cfg={},
                tracker=tracker,
                collect_fk_columns=fk_targets.get(t["name"], set()),
            ):
                rows.extend(batch)
            table_data[t["name"]] = rows

        customer_ids = {r["customer_id"] for r in table_data["customers"]}
        product_ids = {r["product_id"] for r in table_data["products"]}
        order_ids = {r["order_id"] for r in table_data["orders"]}

        self.assertEqual(len(customer_ids), len(table_data["customers"]))
        self.assertEqual(len(order_ids), len(table_data["orders"]))

        for o in table_data["orders"]:
            self.assertIn(o["customer_id"], customer_ids)

        for item in table_data["order_items"]:
            self.assertIn(item["order_id"], order_ids)
            self.assertIn(item["product_id"], product_ids)

    def test_disk_backed_fk_lookup_for_uuids_and_csv(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_file = tmp_path / "parents.csv"
            csv_file.write_text("ext_id,label\nE-10,Alpha\nE-20,Beta\nE-30,Gamma\n", encoding="utf-8")

            fk_prov = ForeignKeyProvider(work_dir=tmp_path)
            try:
                count = fk_prov.register_from_csv("parents", "ext_id", csv_file)
                self.assertEqual(count, 3)
                rng = random.Random(9)
                sampled = {fk_prov.sample_fk("parents", "ext_id", rng) for _ in range(30)}
                self.assertTrue(sampled.issubset({"E-10", "E-20", "E-30"}))
            finally:
                fk_prov.close()
                self.assertFalse((tmp_path / "_fk_lookup.sqlite3").exists())
