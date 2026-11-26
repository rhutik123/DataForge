"""
Backend validation for DataForge schemas, column configs, jobs, and disk space.
Never trust frontend validation alone.
"""

import re
import shutil
from datetime import date, datetime
from typing import Any

from django.conf import settings

IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

SQLITE_RESERVED = {
    "select", "from", "where", "table", "index", "insert", "update", "delete",
    "drop", "create", "alter", "join", "on", "group", "order", "by", "limit",
    "union", "all", "distinct", "as", "and", "or", "not", "null", "primary",
    "key", "foreign", "references", "default", "check", "constraint", "values",
}

SUPPORTED_COLUMN_TYPES = [
    "text",
    "integer",
    "decimal",
    "boolean",
    "date",
    "datetime",
    "categorical",
    "email",
    "phone",
    "url",
    "uuid",
    "unique_id",
    "percentage",
    "foreign_key",
]

SUPPORTED_OUTPUT_FORMATS = ["csv", "xlsx", "json", "jsonl", "sqlite"]

SUPPORTED_LOCALES = [
    ("en_US", "English (United States)"),
    ("en_IN", "English (India)"),
    ("en_GB", "English (United Kingdom)"),
    ("de_DE", "German (Germany)"),
    ("fr_FR", "French (France)"),
    ("es_ES", "Spanish (Spain)"),
    ("pt_BR", "Portuguese (Brazil)"),
    ("ja_JP", "Japanese (Japan)"),
]

SUPPORTED_DISTRIBUTIONS = ["uniform", "normal", "skewed"]


class SchemaValidationError(ValueError):
    """Raised when a dataset or relational schema fails backend validation."""


def validate_identifier(name: Any, kind: str = "column") -> str:
    if not isinstance(name, str):
        raise SchemaValidationError(f"Invalid {kind} name: must be a string.")
    cleaned = name.strip()
    if not cleaned:
        raise SchemaValidationError(f"{kind.capitalize()} name cannot be empty.")
    if not IDENTIFIER_RE.match(cleaned):
        raise SchemaValidationError(
            f"Invalid {kind} name '{cleaned}'. Use letters, numbers, and underscores only, "
            "starting with a letter or underscore (max 64 characters)."
        )
    if cleaned.lower() in SQLITE_RESERVED:
        raise SchemaValidationError(
            f"Invalid {kind} name '{cleaned}': reserved SQL keyword."
        )
    return cleaned


def _parse_date(value: Any, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        val = value.strip()
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.strptime(val, fmt).date()
            except ValueError:
                continue
    raise SchemaValidationError(f"Invalid {label}: '{value}'. Expected YYYY-MM-DD.")


def validate_column(
    col: dict[str, Any],
    existing_names: set[str],
    all_tables: dict[str, set[str]] | None = None,
    current_table: str | None = None,
) -> dict[str, Any]:
    if not isinstance(col, dict):
        raise SchemaValidationError("Each column definition must be an object.")

    name = validate_identifier(col.get("name", ""), kind="column")
    lower_name = name.lower()
    if lower_name in existing_names:
        raise SchemaValidationError(f"Duplicate column name '{name}'.")
    existing_names.add(lower_name)

    col_type = str(col.get("type", "")).strip().lower()
    if col_type not in SUPPORTED_COLUMN_TYPES:
        raise SchemaValidationError(
            f"Unsupported data type '{col_type}' for column '{name}'."
        )

    nullable = bool(col.get("nullable", False))
    unique = bool(col.get("unique", False))
    is_primary_key = bool(col.get("is_primary_key", False))
    if is_primary_key:
        unique = True
        nullable = False

    distribution = str(col.get("distribution", "uniform")).strip().lower()
    if distribution not in SUPPORTED_DISTRIBUTIONS:
        raise SchemaValidationError(
            f"Unsupported distribution '{distribution}' for column '{name}'."
        )

    cleaned: dict[str, Any] = {
        "name": name,
        "type": col_type,
        "nullable": nullable,
        "unique": unique,
        "is_primary_key": is_primary_key,
        "distribution": distribution,
        "description": str(col.get("description", "")).strip()[:300],
    }

    if col_type in ("integer", "decimal", "percentage"):
        default_min = 0 if col_type == "percentage" else 0
        default_max = 100 if col_type == "percentage" else 1000
        raw_min = col.get("min_value", default_min)
        raw_max = col.get("max_value", default_max)
        try:
            min_val = float(raw_min) if raw_min not in (None, "") else float(default_min)
            max_val = float(raw_max) if raw_max not in (None, "") else float(default_max)
        except (TypeError, ValueError):
            raise SchemaValidationError(
                f"Numeric min/max values for column '{name}' must be valid numbers."
            )
        if min_val > max_val:
            raise SchemaValidationError(
                f"Minimum value ({min_val}) cannot exceed maximum value ({max_val}) "
                f"for column '{name}'."
            )
        if col_type == "integer":
            cleaned["min_value"] = int(min_val)
            cleaned["max_value"] = int(max_val)
        else:
            cleaned["min_value"] = min_val
            cleaned["max_value"] = max_val

        raw_dec = col.get("decimal_places", 2 if col_type != "integer" else 0)
        try:
            dec_places = int(raw_dec) if raw_dec not in (None, "") else 2
        except (TypeError, ValueError):
            raise SchemaValidationError(
                f"Decimal places for column '{name}' must be an integer."
            )
        if dec_places < 0 or dec_places > 10:
            raise SchemaValidationError(
                f"Decimal places for column '{name}' must be between 0 and 10."
            )
        cleaned["decimal_places"] = dec_places

    elif col_type in ("date", "datetime"):
        raw_start = col.get("start_date") or "2022-01-01"
        raw_end = col.get("end_date") or "2026-12-31"
        start_d = _parse_date(raw_start, f"start_date for '{name}'")
        end_d = _parse_date(raw_end, f"end_date for '{name}'")
        if start_d > end_d:
            raise SchemaValidationError(
                f"Start date ({start_d}) cannot be after end date ({end_d}) "
                f"for column '{name}'."
            )
        cleaned["start_date"] = start_d.isoformat()
        cleaned["end_date"] = end_d.isoformat()

    elif col_type == "categorical":
        raw_cats = col.get("categories", [])
        if isinstance(raw_cats, str):
            categories = [c.strip() for c in raw_cats.split(",") if c.strip()]
        elif isinstance(raw_cats, list):
            categories = [str(c).strip() for c in raw_cats if str(c).strip()]
        else:
            categories = []
        if not categories:
            raise SchemaValidationError(
                f"Categorical column '{name}' must have at least one allowed value."
            )
        cleaned["categories"] = categories

        raw_weights = col.get("weights")
        if raw_weights not in (None, "", []):
            if isinstance(raw_weights, str):
                try:
                    weights = [float(w.strip()) for w in raw_weights.split(",") if w.strip()]
                except ValueError:
                    raise SchemaValidationError(
                        f"Weights for column '{name}' must be numeric."
                    )
            elif isinstance(raw_weights, list):
                try:
                    weights = [float(w) for w in raw_weights]
                except (TypeError, ValueError):
                    raise SchemaValidationError(
                        f"Weights for column '{name}' must be numeric."
                    )
            else:
                raise SchemaValidationError(f"Invalid weights format for column '{name}'.")

            if len(weights) != len(categories):
                raise SchemaValidationError(
                    f"Weights count ({len(weights)}) must match categories count "
                    f"({len(categories)}) for column '{name}'."
                )
            if any(w < 0 for w in weights) or sum(weights) <= 0:
                raise SchemaValidationError(
                    f"Weights for column '{name}' must be non-negative with positive sum."
                )
            cleaned["weights"] = weights

    elif col_type == "unique_id":
        prefix = str(col.get("prefix", "ID-")).strip()[:20] or "ID-"
        cleaned["prefix"] = prefix
        cleaned["unique"] = True

    elif col_type == "uuid":
        cleaned["unique"] = True

    elif col_type == "text":
        cleaned["text_kind"] = str(col.get("text_kind", "word")).strip()

    elif col_type == "foreign_key":
        ref_table = str(col.get("ref_table", "")).strip()
        ref_column = str(col.get("ref_column", "")).strip()
        if not ref_table or not ref_column:
            raise SchemaValidationError(
                f"Foreign key column '{name}' must specify both referenced table and column."
            )
        if current_table and ref_table == current_table:
            raise SchemaValidationError(
                f"Foreign key column '{name}' cannot reference its own table '{current_table}'."
            )
        if all_tables is not None:
            if ref_table not in all_tables:
                raise SchemaValidationError(
                    f"Foreign key '{name}' references unknown table '{ref_table}'."
                )
            if ref_column not in all_tables[ref_table]:
                raise SchemaValidationError(
                    f"Foreign key '{name}' references unknown column '{ref_column}' "
                    f"in table '{ref_table}'."
                )
        cleaned["ref_table"] = ref_table
        cleaned["ref_column"] = ref_column

    if isinstance(col.get("rule"), dict):
        cleaned["rule"] = col["rule"]

    return cleaned


def validate_quality_config(quality: Any, valid_columns: set[str]) -> dict[str, Any]:
    if not quality:
        return {
            "missing_pct": 0.0,
            "duplicate_pct": 0.0,
            "duplicate_mode": "business",
            "outlier_pct": 0.0,
            "inconsistent_case_pct": 0.0,
            "whitespace_pct": 0.0,
            "invalid_email_pct": 0.0,
            "broken_fk_pct": 0.0,
            "temporal_error_pct": 0.0,
            "target_columns": [],
            "allow_corrupt_keys": False,
            "sqlite_skip_constraints": False,
        }
    if not isinstance(quality, dict):
        raise SchemaValidationError("Quality configuration must be an object.")

    pct_fields = [
        "missing_pct",
        "duplicate_pct",
        "outlier_pct",
        "inconsistent_case_pct",
        "whitespace_pct",
        "invalid_email_pct",
        "broken_fk_pct",
        "temporal_error_pct",
    ]
    cleaned: dict[str, Any] = {}
    for field in pct_fields:
        raw = quality.get(field, 0.0)
        try:
            val = float(raw) if raw not in (None, "") else 0.0
        except (TypeError, ValueError):
            raise SchemaValidationError(f"Quality setting '{field}' must be a number.")
        if val < 0 or val > 50:
            raise SchemaValidationError(
                f"Quality setting '{field}' must be between 0 and 50 percent."
            )
        cleaned[field] = val

    dup_mode = str(quality.get("duplicate_mode", "business")).strip().lower()
    if dup_mode not in ("business", "exact", "duplicate_pk"):
        dup_mode = "business"
    cleaned["duplicate_mode"] = dup_mode

    raw_targets = quality.get("target_columns", [])
    if isinstance(raw_targets, str):
        targets = [c.strip() for c in raw_targets.split(",") if c.strip()]
    elif isinstance(raw_targets, list):
        targets = [str(c).strip() for c in raw_targets if str(c).strip()]
    else:
        targets = []

    if valid_columns:
        targets = [t for t in targets if t in valid_columns]

    cleaned["target_columns"] = targets
    cleaned["allow_corrupt_keys"] = bool(quality.get("allow_corrupt_keys", False))
    cleaned["sqlite_skip_constraints"] = bool(quality.get("sqlite_skip_constraints", False))
    return cleaned


def topological_sort_tables(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order tables so referenced parent tables are generated before child tables."""
    by_name = {t["name"]: t for t in tables}
    deps: dict[str, set[str]] = {t["name"]: set() for t in tables}

    for t in tables:
        for col in t["columns"]:
            if col["type"] == "foreign_key":
                ref_t = col["ref_table"]
                if ref_t in by_name:
                    deps[t["name"]].add(ref_t)

    ordered: list[dict[str, Any]] = []
    visited: dict[str, int] = {}  # 0=visiting, 1=done

    def visit(name: str) -> None:
        state = visited.get(name)
        if state == 1:
            return
        if state == 0:
            raise SchemaValidationError(
                f"Circular foreign key dependency detected involving table '{name}'."
            )
        visited[name] = 0
        for dep in deps[name]:
            visit(dep)
        visited[name] = 1
        ordered.append(by_name[name])

    for t in tables:
        visit(t["name"])

    return ordered


def validate_configuration(config: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise SchemaValidationError("Configuration must be a JSON object.")

    dataset_name = str(config.get("dataset_name", "")).strip()
    if not dataset_name:
        raise SchemaValidationError("Dataset name is required.")
    if len(dataset_name) > 200:
        raise SchemaValidationError("Dataset name must be 200 characters or fewer.")

    output_format = str(config.get("output_format", "csv")).strip().lower()
    if output_format not in SUPPORTED_OUTPUT_FORMATS:
        raise SchemaValidationError(f"Unsupported export format '{output_format}'.")

    locale = str(config.get("locale", "en_US")).strip()
    valid_locales = {code for code, _ in SUPPORTED_LOCALES}
    if locale not in valid_locales:
        locale = "en_US"

    raw_tables = config.get("tables", [])
    if not isinstance(raw_tables, list) or not raw_tables:
        raise SchemaValidationError("At least one table must be defined.")

    max_rows = getattr(settings, "DATAFORGE_MAX_ROWS_PER_JOB", 10_000_000)
    total_rows = 0
    table_names_seen: set[str] = set()
    table_col_map: dict[str, set[str]] = {}

    # First pass: collect table names and column names for FK validation
    for t in raw_tables:
        if not isinstance(t, dict):
            raise SchemaValidationError("Each table must be an object.")
        t_name = validate_identifier(t.get("name", ""), kind="table")
        if t_name.lower() in table_names_seen:
            raise SchemaValidationError(f"Duplicate table name '{t_name}'.")
        table_names_seen.add(t_name.lower())

        cols = t.get("columns", [])
        if not isinstance(cols, list) or not cols:
            raise SchemaValidationError(
                f"Table '{t_name}' must have at least one column."
            )
        table_col_map[t_name] = {
            str(c.get("name", "")).strip() for c in cols if isinstance(c, dict)
        }

    # Second pass: full validation of each table and column
    cleaned_tables: list[dict[str, Any]] = []
    all_column_names: set[str] = set()
    for t in raw_tables:
        t_name = validate_identifier(t.get("name", ""), kind="table")
        is_external = bool(t.get("is_external", False))

        try:
            row_count = int(t.get("row_count", 0))
        except (TypeError, ValueError):
            raise SchemaValidationError(
                f"Row count for table '{t_name}' must be an integer."
            )
        if row_count < 1:
            raise SchemaValidationError(
                f"Row count for table '{t_name}' must be at least 1."
            )
        total_rows += row_count
        if total_rows > max_rows:
            raise SchemaValidationError(
                f"Total requested rows ({total_rows:,}) exceeds the configured safety limit "
                f"of {max_rows:,} rows per job."
            )

        existing_cols: set[str] = set()
        cleaned_cols: list[dict[str, Any]] = []
        for col in t.get("columns", []):
            cleaned_col = validate_column(
                col,
                existing_names=existing_cols,
                all_tables=table_col_map,
                current_table=t_name,
            )
            cleaned_cols.append(cleaned_col)
            all_column_names.add(cleaned_col["name"])

        table_entry: dict[str, Any] = {
            "name": t_name,
            "row_count": row_count,
            "columns": cleaned_cols,
            "is_external": is_external,
        }
        if isinstance(t.get("entity_metadata_cols"), list):
            table_entry["entity_metadata_cols"] = [str(x) for x in t["entity_metadata_cols"]]
        if is_external and t.get("source_file"):
            table_entry["source_file"] = str(t["source_file"])
            table_entry["id_column"] = str(t.get("id_column", ""))
        cleaned_tables.append(table_entry)

    ordered_tables = topological_sort_tables(cleaned_tables)
    quality = validate_quality_config(config.get("quality"), all_column_names)

    if output_format == "sqlite" and not quality.get("sqlite_skip_constraints", False):
        if quality.get("broken_fk_pct", 0) > 0 or quality.get("allow_corrupt_keys") or (
            quality.get("duplicate_pct", 0) > 0 and quality.get("duplicate_mode") in ("exact", "duplicate_pk")
        ):
            raise SchemaValidationError(
                "Intentional key or foreign-key corruption conflicts with SQLite PRIMARY KEY / FOREIGN KEY "
                "constraints. Either enable 'Export SQLite without constraints' or choose CSV/JSON export."
            )
        if quality.get("missing_pct", 0) > 0:
            has_nullable = any(
                col.get("nullable") and not col.get("is_primary_key")
                for t in ordered_tables
                for col in t["columns"]
            )
            if not has_nullable:
                raise SchemaValidationError(
                    "SQLite NOT NULL columns cannot receive missing values unless at least one column is "
                    "marked Nullable, 'Export SQLite without constraints' is enabled, or you export to CSV/JSON."
                )

    raw_seed = config.get("seed")
    seed: int | None = None
    if raw_seed not in (None, ""):
        try:
            seed = int(raw_seed)
        except (TypeError, ValueError):
            raise SchemaValidationError("Random seed must be an integer.")

    return {
        "dataset_name": dataset_name,
        "output_format": output_format,
        "locale": locale,
        "seed": seed,
        "tables": ordered_tables,
        "quality": quality,
        "total_rows": total_rows,
    }


def check_disk_space(min_mb: int | None = None) -> tuple[bool, float]:
    """Return (has_enough_space, free_mb) for the generated output directory."""
    required_mb = min_mb if min_mb is not None else getattr(
        settings, "DATAFORGE_MIN_FREE_DISK_MB", 200
    )
    target_dir = settings.DATAFORGE_GENERATED_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(target_dir)
    free_mb = usage.free / (1024 * 1024)
    return free_mb >= required_mb, free_mb
