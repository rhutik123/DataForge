import csv
import json
import sqlite3
import tempfile
from pathlib import Path

from django.test import TestCase
from openpyxl import load_workbook

from generator.services.exports import get_exporter


class ExportFormatTests(TestCase):
    def setUp(self):
        self.tables = [
            {
                "name": "users",
                "row_count": 3,
                "columns": [
                    {"name": "user_id", "type": "unique_id", "is_primary_key": True},
                    {"name": "score", "type": "integer"},
                ],
            },
            {
                "name": "orders",
                "row_count": 3,
                "columns": [
                    {"name": "order_id", "type": "unique_id", "is_primary_key": True},
                    {"name": "user_id", "type": "foreign_key", "ref_table": "users", "ref_column": "user_id"},
                ],
            },
        ]
        self.data = {
            "users": [
                {"user_id": "U-1", "score": 90},
                {"user_id": "U-2", "score": 80},
                {"user_id": "U-3", "score": 70},
            ],
            "orders": [
                {"order_id": "O-1", "user_id": "U-1"},
                {"order_id": "O-2", "user_id": "U-2"},
                {"order_id": "O-3", "user_id": "U-1"},
            ],
        }

    def test_csv_single_table_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = get_exporter("csv", Path(tmp), "single", [self.tables[0]])
            exp.start_table(self.tables[0])
            exp.write_batch(self.tables[0], self.data["users"])
            exp.finish_table(self.tables[0])
            out = exp.close()
            with open(out, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], ["user_id", "score"])
            self.assertEqual(len(rows), 4)

    def test_xlsx_sheet_splitting_at_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = get_exporter("xlsx", Path(tmp), "split_test", [self.tables[0]], max_rows_per_sheet=3)
            exp.start_table(self.tables[0])
            exp.write_batch(self.tables[0], self.data["users"])
            exp.finish_table(self.tables[0])
            out = exp.close()

            wb = load_workbook(out, read_only=True)
            self.assertEqual(len(wb.sheetnames), 2)
            self.assertTrue(len(exp.notes) > 0)
            wb.close()

    def test_json_and_jsonl_and_sqlite_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # JSON multi-table
            jexp = get_exporter("json", tmp_path, "multi", self.tables)
            for t in self.tables:
                jexp.start_table(t)
                jexp.write_batch(t, self.data[t["name"]])
                jexp.finish_table(t)
            jout = jexp.close()
            loaded = json.loads(jout.read_text(encoding="utf-8"))
            self.assertEqual(len(loaded["users"]), 3)
            self.assertEqual(len(loaded["orders"]), 3)

            # JSONL single-table
            l_exp = get_exporter("jsonl", tmp_path, "events", [self.tables[0]])
            l_exp.start_table(self.tables[0])
            l_exp.write_batch(self.tables[0], self.data["users"])
            l_exp.finish_table(self.tables[0])
            lout = l_exp.close()
            lines = lout.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 3)

            # SQLite multi-table with FK
            sexp = get_exporter("sqlite", tmp_path, "db", self.tables)
            for t in self.tables:
                sexp.start_table(t)
                sexp.write_batch(t, self.data[t["name"]])
                sexp.finish_table(t)
            sout = sexp.close()

            conn = sqlite3.connect(sout)
            cnt = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            fk_list = conn.execute("PRAGMA foreign_key_list('orders')").fetchall()
            fk_check = conn.execute("PRAGMA foreign_key_check;").fetchall()
            conn.close()
            self.assertEqual(cnt, 3)
            self.assertEqual(len(fk_list), 1)
            self.assertEqual(len(fk_check), 0)

    def test_sqlite_rejects_corrupt_keys_unless_explicitly_allowed(self):
        from generator.services.validation import SchemaValidationError, validate_configuration

        cfg = {
            "dataset_name": "Bad SQLite",
            "output_format": "sqlite",
            "tables": self.tables,
            "quality": {"broken_fk_pct": 5.0},
        }
        with self.assertRaises(SchemaValidationError):
            validate_configuration(cfg)

        cfg["quality"]["sqlite_skip_constraints"] = True
        validated = validate_configuration(cfg)
        self.assertTrue(validated["quality"]["sqlite_skip_constraints"])
