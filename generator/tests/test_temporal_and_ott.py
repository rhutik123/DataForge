import random
import shutil
from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from faker import Faker

from generator.models import GenerationJob
from generator.services.generation import generate_table_batches
from generator.services.quality import QualityTracker
from generator.services.relationships import ForeignKeyProvider
from generator.services.schema import RELATIONAL_PRESETS, build_smart_schema
from generator.services.temporal import TemporalValidator, parse_date_safe, parse_datetime_safe
from generator.services.validation import validate_configuration


class TemporalAndDomainTests(TestCase):
    def test_ott_subscription_chronology_zero_violations(self):
        cfg = validate_configuration(
            build_smart_schema("ott_subscriptions", "OTT Sub Chronology", row_count=500, column_count=15)
        )
        rng = random.Random(101)
        faker = Faker("en_US")
        faker.seed_instance(101)
        validator = TemporalValidator(cfg["tables"])
        tracker = QualityTracker({})
        fk_prov = ForeignKeyProvider()

        rows = []
        for batch in generate_table_batches(
            table_cfg=cfg["tables"][0],
            batch_size=250,
            rng=rng,
            faker=faker,
            fk_provider=fk_prov,
            quality_cfg={},
            tracker=tracker,
            temporal_validator=validator,
        ):
            rows.extend(batch)

        self.assertEqual(len(rows), 500)
        report = validator.to_report()
        self.assertEqual(report["records_checked"], 500)
        self.assertEqual(report["total_violations"], 0)

        for r in rows:
            signup = parse_date_safe(r["account_signup_date"])
            sub_start = parse_date_safe(r["subscription_start_date"])
            sub_end = parse_date_safe(r["subscription_end_date"])
            self.assertLessEqual(signup, sub_start)
            self.assertLessEqual(sub_start, sub_end)
            if r["subscription_status"] == "Cancelled":
                cancel = parse_date_safe(r["cancellation_date"])
                self.assertIsNotNone(cancel)
                self.assertGreaterEqual(cancel, sub_start)
            else:
                self.assertIsNone(r["cancellation_date"])

    def test_intentional_temporal_error_injection_is_detected(self):
        cfg = validate_configuration({
            "dataset_name": "Dirty Dates",
            "output_format": "csv",
            "tables": build_smart_schema("ott_subscriptions", "Dirty Dates", row_count=200, column_count=15)["tables"],
            "quality": {"temporal_error_pct": 20.0},
        })
        rng = random.Random(202)
        faker = Faker("en_US")
        faker.seed_instance(202)
        validator = TemporalValidator(cfg["tables"])
        tracker = QualityTracker(cfg["quality"])

        list(generate_table_batches(
            table_cfg=cfg["tables"][0],
            batch_size=200,
            rng=rng,
            faker=faker,
            fk_provider=ForeignKeyProvider(),
            quality_cfg=cfg["quality"],
            tracker=tracker,
            temporal_validator=validator,
        ))
        self.assertGreater(tracker.counts["temporal_violations"], 0)
        self.assertGreater(validator.to_report()["total_violations"], 0)

    def test_ecommerce_entity_consistency_and_varied_baskets(self):
        cfg = validate_configuration({
            "dataset_name": "Ecom Realism",
            "output_format": "json",
            "tables": RELATIONAL_PRESETS["ecommerce_db"]["tables"],
        })
        job = GenerationJob.objects.create(
            dataset_name=cfg["dataset_name"],
            mode="relational",
            configuration=cfg,
            seed=303,
            status="queued",
            total_rows=cfg["total_rows"],
            table_count=len(cfg["tables"]),
            column_count=sum(len(t["columns"]) for t in cfg["tables"]),
            output_format="json",
        )
        try:
            call_command("run_generation_worker", "--once")
            job.refresh_from_db()
            self.assertEqual(job.status, "completed")
            self.assertEqual(job.quality_summary["temporal_validation"]["total_violations"], 0)

            import json
            out_path = Path(settings.MEDIA_ROOT) / job.file_path
            data = json.loads(out_path.read_text(encoding="utf-8"))

            cust_map = {c["customer_id"]: c for c in data["customers"]}
            prod_map = {p["product_id"]: p for p in data["products"]}

            for o in data["orders"]:
                c = cust_map[o["customer_id"]]
                self.assertEqual(o["customer_city"], c["city"])
                self.assertLessEqual(parse_date_safe(c["signup_date"]), parse_date_safe(o["order_date"]))
                self.assertLessEqual(parse_date_safe(o["order_date"]), parse_date_safe(o["delivery_date"]))

            quantities = set()
            for item in data["order_items"]:
                p = prod_map[item["product_id"]]
                self.assertEqual(item["product_category"], p["category"])
                self.assertEqual(item["unit_price"], p["unit_price"])
                expected = round(item["quantity"] * item["unit_price"] * (1.0 - item["discount_pct"] / 100.0), 2)
                self.assertAlmostEqual(item["line_total"], expected, places=2)
                quantities.add(item["quantity"])
            self.assertGreater(len(quantities), 1)
        finally:
            shutil.rmtree(Path(settings.DATAFORGE_GENERATED_DIR) / str(job.id), ignore_errors=True)
            job.delete()

    def test_ott_full_relational_database_sqlite_export(self):
        cfg = validate_configuration({
            "dataset_name": "OTT Full DB",
            "output_format": "sqlite",
            "tables": RELATIONAL_PRESETS["ott_db"]["tables"],
        })
        job = GenerationJob.objects.create(
            dataset_name=cfg["dataset_name"],
            mode="relational",
            configuration=cfg,
            seed=404,
            status="queued",
            total_rows=cfg["total_rows"],
            table_count=len(cfg["tables"]),
            column_count=sum(len(t["columns"]) for t in cfg["tables"]),
            output_format="sqlite",
        )
        try:
            call_command("run_generation_worker", "--once")
            job.refresh_from_db()
            self.assertEqual(job.status, "completed")
            self.assertEqual(job.quality_summary["temporal_validation"]["total_violations"], 0)

            import sqlite3
            db_path = Path(settings.MEDIA_ROOT) / job.file_path
            conn = sqlite3.connect(db_path)
            fk_issues = conn.execute("PRAGMA foreign_key_check;").fetchall()
            session_cnt = conn.execute("SELECT COUNT(*) FROM watch_sessions").fetchone()[0]
            bad_sessions = conn.execute(
                "SELECT COUNT(*) FROM watch_sessions WHERE watch_end_time < watch_start_time"
            ).fetchone()[0]
            conn.close()

            self.assertEqual(len(fk_issues), 0)
            self.assertEqual(session_cnt, 1500)
            self.assertEqual(bad_sessions, 0)
        finally:
            shutil.rmtree(Path(settings.DATAFORGE_GENERATED_DIR) / str(job.id), ignore_errors=True)
            job.delete()
