from django.test import TestCase

from generator.services.schema import build_smart_schema
from generator.services.validation import SchemaValidationError, validate_configuration


class SchemaValidationTests(TestCase):
    def test_valid_smart_schema_exact_columns(self):
        schema = build_smart_schema(
            template_key="students",
            dataset_name="Student Test",
            row_count=100,
            column_count=12,
        )
        validated = validate_configuration(schema)
        self.assertEqual(len(validated["tables"][0]["columns"]), 12)
        self.assertEqual(validated["tables"][0]["row_count"], 100)

    def test_smart_schema_exceeding_base_template_columns(self):
        schema = build_smart_schema(
            template_key="api_logs",
            dataset_name="Wide API Logs",
            row_count=50,
            column_count=22,
        )
        validated = validate_configuration(schema)
        self.assertEqual(len(validated["tables"][0]["columns"]), 22)

    def test_duplicate_column_names_rejected(self):
        cfg = {
            "dataset_name": "Dup Cols",
            "output_format": "csv",
            "tables": [
                {
                    "name": "tbl",
                    "row_count": 10,
                    "columns": [
                        {"name": "id", "type": "integer"},
                        {"name": "ID", "type": "text"},
                    ],
                }
            ],
        }
        with self.assertRaises(SchemaValidationError):
            validate_configuration(cfg)

    def test_invalid_type_rejected(self):
        cfg = {
            "dataset_name": "Bad Type",
            "output_format": "csv",
            "tables": [
                {
                    "name": "tbl",
                    "row_count": 10,
                    "columns": [{"name": "col1", "type": "nonexistent_type"}],
                }
            ],
        }
        with self.assertRaises(SchemaValidationError):
            validate_configuration(cfg)

    def test_negative_and_excessive_row_counts_rejected(self):
        cfg = build_smart_schema("students", "Bad Rows", row_count=0, column_count=5)
        with self.assertRaises(SchemaValidationError):
            validate_configuration(cfg)

        cfg_huge = build_smart_schema("students", "Huge Rows", row_count=99_000_000, column_count=5)
        with self.assertRaises(SchemaValidationError):
            validate_configuration(cfg_huge)
