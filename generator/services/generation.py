"""
Core synthetic data generation engine.
Uses Python generators and batch processing for multi-million-row scalability.
"""

import random
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Iterator

from faker import Faker

from .quality import QualityTracker, apply_quality_to_batch
from .relationships import ForeignKeyProvider


PRODUCT_ADJECTIVES = [
    "Pro", "Ultra", "Compact", "Eco", "Smart", "Classic", "Wireless", "Portable",
    "Essential", "Premium", "Heavy-Duty", "Lite",
]
PRODUCT_NOUNS = [
    "Headphones", "Backpack", "Keyboard", "Monitor", "Coffee Maker", "Desk Lamp",
    "Water Bottle", "Running Shoes", "Notebook", "Router", "Blender", "Jacket",
]
COURSE_PREFIXES = [
    "Introduction to", "Applied", "Foundations of", "Advanced", "Principles of",
    "Statistical", "Modern", "Computational",
]
COURSE_TOPICS = [
    "Data Science", "Algorithms", "Linear Algebra", "Macroeconomics",
    "Molecular Biology", "Database Systems", "Machine Learning", "Corporate Finance",
]


def _parse_iso_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def _sample_numeric(
    col: dict[str, Any],
    rng: random.Random,
    is_int: bool = False,
) -> int | float:
    min_v = float(col.get("min_value", 0))
    max_v = float(col.get("max_value", 1000))
    if min_v >= max_v:
        return int(min_v) if is_int else round(min_v, int(col.get("decimal_places", 2)))

    dist = col.get("distribution", "uniform")
    if dist == "normal":
        mean = (min_v + max_v) / 2.0
        std = (max_v - min_v) / 6.0
        val = rng.gauss(mean, std)
        val = max(min_v, min(max_v, val))
    elif dist == "skewed":
        # Beta-like right skew using power of uniform
        u = rng.random() ** 2.2
        val = min_v + (max_v - min_v) * u
    else:
        val = rng.uniform(min_v, max_v)

    if is_int:
        return int(round(val))
    dec = int(col.get("decimal_places", 2))
    return round(val, dec)


def _build_faker_pools(
    columns: list[dict[str, Any]],
    faker: Faker,
    pool_size: int = 1500,
) -> dict[str, list[str]]:
    """
    Pre-generate realistic value pools with Faker for non-unique text/contact
    columns so multi-million-row generation stays fast and memory-bounded.
    """
    pools: dict[str, list[str]] = {}
    needed_kinds: set[str] = set()
    for col in columns:
        if col.get("unique") and col["type"] in ("email", "phone", "url"):
            continue
        if col["type"] == "text":
            needed_kinds.add(col.get("text_kind", "word"))
        elif col["type"] in ("email", "phone", "url"):
            needed_kinds.add(col["type"])

    for kind in needed_kinds:
        if kind == "first_name":
            pools[kind] = [faker.first_name() for _ in range(pool_size)]
        elif kind == "last_name":
            pools[kind] = [faker.last_name() for _ in range(pool_size)]
        elif kind == "name":
            pools[kind] = [faker.name() for _ in range(pool_size)]
        elif kind == "city":
            pools[kind] = [faker.city() for _ in range(pool_size)]
        elif kind == "country":
            pools[kind] = [faker.country() for _ in range(pool_size)]
        elif kind == "job":
            pools[kind] = [faker.job() for _ in range(pool_size)]
        elif kind == "ipv4":
            pools[kind] = [faker.ipv4_public() for _ in range(pool_size)]
        elif kind == "sentence":
            pools[kind] = [faker.sentence(nb_words=8) for _ in range(min(pool_size, 500))]
        elif kind == "product":
            pools[kind] = [
                f"{a} {n}" for a in PRODUCT_ADJECTIVES for n in PRODUCT_NOUNS
            ]
        elif kind == "course":
            pools[kind] = [
                f"{p} {t}" for p in COURSE_PREFIXES for t in COURSE_TOPICS
            ]
        elif kind == "email":
            pools[kind] = [faker.email() for _ in range(pool_size)]
        elif kind == "phone":
            pools[kind] = [faker.phone_number() for _ in range(pool_size)]
        elif kind == "url":
            pools[kind] = [faker.url() for _ in range(min(pool_size, 600))]
        else:
            pools[kind] = [faker.word().capitalize() for _ in range(pool_size)]

    return pools


def _apply_rule(
    col: dict[str, Any],
    row: dict[str, Any],
    rng: random.Random,
) -> Any | None:
    """Evaluate declarative, safe correlation rules (never eval)."""
    rule = col.get("rule")
    if not isinstance(rule, dict):
        return None
    rtype = rule.get("type")

    if rtype == "grade_from_score":
        score = row.get(rule.get("source", "marks"))
        if score is None:
            return "F"
        s = float(score)
        if s >= 90:
            return "A"
        if s >= 80:
            return "B"
        if s >= 70:
            return "C"
        if s >= 60:
            return "D"
        return "F"

    if rtype == "multiply_discount":
        qty = float(row.get(rule.get("qty", "quantity")) or 1)
        price = float(row.get(rule.get("price", "unit_price")) or 0)
        disc = float(row.get(rule.get("discount", "discount_pct")) or 0)
        return round(qty * price * (1.0 - disc / 100.0), 2)

    if rtype == "salary_by_seniority":
        lvl = str(row.get(rule.get("source", "seniority_level")) or "Mid")
        bands = {
            "Junior": (35000.0, 62000.0),
            "Mid": (60000.0, 98000.0),
            "Senior": (95000.0, 145000.0),
            "Lead": (130000.0, 180000.0),
            "Director": (165000.0, 240000.0),
        }
        lo, hi = bands.get(lvl, (50000.0, 100000.0))
        return round(rng.uniform(lo, hi), 2)

    return None


def _generate_cell_value(
    col: dict[str, Any],
    row_idx: int,
    total_rows: int,
    rng: random.Random,
    pools: dict[str, list[str]],
    fk_provider: ForeignKeyProvider,
    broken_fk_pct: float,
    tracker: QualityTracker,
    row_so_far: dict[str, Any],
) -> Any:
    # Only inject column-level nulls if explicitly configured via null_pct
    col_null_pct = float(col.get("null_pct", 0.0) or 0.0)
    if col_null_pct > 0 and col.get("nullable") and not col.get("is_primary_key"):
        if rng.random() * 100.0 < col_null_pct:
            return None

    # Check declarative correlation rule first
    rule_val = _apply_rule(col, row_so_far, rng)
    if rule_val is not None:
        return rule_val

    ctype = col["type"]

    if ctype == "unique_id":
        prefix = col.get("prefix", "ID-")
        width = max(5, len(str(total_rows)))
        return f"{prefix}{row_idx + 1:0{width}d}"

    if ctype == "uuid":
        return str(uuid.UUID(int=rng.getrandbits(128), version=4))

    if ctype == "integer":
        if col.get("unique"):
            base = int(col.get("min_value", 1))
            return base + row_idx
        return _sample_numeric(col, rng, is_int=True)

    if ctype in ("decimal", "percentage"):
        return _sample_numeric(col, rng, is_int=False)

    if ctype == "boolean":
        return rng.random() < 0.5

    if ctype == "date":
        start_d = _parse_iso_date(col.get("start_date", "2022-01-01"))
        end_d = _parse_iso_date(col.get("end_date", "2026-12-31"))
        span = max(0, (end_d - start_d).days)
        chosen = start_d + timedelta(days=rng.randint(0, span))
        return chosen.isoformat()

    if ctype == "datetime":
        start_d = _parse_iso_date(col.get("start_date", "2022-01-01"))
        end_d = _parse_iso_date(col.get("end_date", "2026-12-31"))
        span_seconds = max(0, int((end_d - start_d).days) * 86400 + 86399)
        dt = datetime(start_d.year, start_d.month, start_d.day) + timedelta(
            seconds=rng.randint(0, span_seconds)
        )
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    if ctype == "categorical":
        cats = col["categories"]
        weights = col.get("weights")
        if weights:
            return rng.choices(cats, weights=weights, k=1)[0]
        return cats[rng.randrange(len(cats))]

    if ctype == "email":
        if col.get("unique"):
            return f"user{row_idx + 1}_{rng.randint(100, 999)}@example.com"
        pool = pools["email"]
        return pool[rng.randrange(len(pool))]

    if ctype == "phone":
        if col.get("unique"):
            return f"+1-555-{row_idx + 1000000:07d}"
        pool = pools["phone"]
        return pool[rng.randrange(len(pool))]

    if ctype == "url":
        if col.get("unique"):
            return f"https://example.com/item/{row_idx + 1}"
        pool = pools["url"]
        return pool[rng.randrange(len(pool))]

    if ctype == "foreign_key":
        val = fk_provider.sample_fk(
            col["ref_table"],
            col["ref_column"],
            rng=rng,
            broken_pct=broken_fk_pct,
        )
        if isinstance(val, str) and val.startswith("BROKEN-FK-"):
            tracker.counts["broken_foreign_keys"] += 1
        return val

    # Default: text
    kind = col.get("text_kind", "word")
    pool = pools.get(kind) or pools.get("word") or ["Sample"]
    val = pool[rng.randrange(len(pool))]
    if col.get("unique"):
        return f"{val}_{row_idx + 1}"
    return val


def generate_table_batches(
    table_cfg: dict[str, Any],
    batch_size: int,
    rng: random.Random,
    faker: Faker,
    fk_provider: ForeignKeyProvider,
    quality_cfg: dict[str, Any],
    tracker: QualityTracker,
    collect_fk_columns: set[str] | None = None,
    sqlite_strict: bool = False,
) -> Iterator[list[dict[str, Any]]]:
    """
    Yield batches of generated row dicts for a single table.
    Never materializes the full table in memory.
    """
    total_rows = int(table_cfg["row_count"])
    columns = table_cfg["columns"]
    pools = _build_faker_pools(columns, faker)
    broken_fk_pct = float(quality_cfg.get("broken_fk_pct", 0.0) or 0.0)
    collect_fk_columns = set(collect_fk_columns or set())

    # Register predictable unique_ids immediately in O(1) memory; use disk-backed SQLite for others
    disk_fk_cols: set[str] = set()
    for col in columns:
        if col["name"] in collect_fk_columns:
            if col["type"] == "unique_id":
                fk_provider.register_predictable_unique_id(
                    table_cfg["name"],
                    col["name"],
                    col.get("prefix", "ID-"),
                    total_rows,
                )
            else:
                fk_provider.create_disk_source(table_cfg["name"], col["name"])
                disk_fk_cols.add(col["name"])

    generated = 0
    while generated < total_rows:
        current_batch_size = min(batch_size, total_rows - generated)
        batch: list[dict[str, Any]] = []
        batch_fk_vals: dict[str, list[Any]] = {c: [] for c in disk_fk_cols}

        for offset in range(current_batch_size):
            row_idx = generated + offset
            row: dict[str, Any] = {}
            for col in columns:
                val = _generate_cell_value(
                    col=col,
                    row_idx=row_idx,
                    total_rows=total_rows,
                    rng=rng,
                    pools=pools,
                    fk_provider=fk_provider,
                    broken_fk_pct=broken_fk_pct,
                    tracker=tracker,
                    row_so_far=row,
                )
                row[col["name"]] = val
                if col["name"] in batch_fk_vals and val is not None:
                    batch_fk_vals[col["name"]].append(val)
            batch.append(row)

        for cname, vals in batch_fk_vals.items():
            if vals:
                fk_provider.append_disk_values(table_cfg["name"], cname, vals)

        batch = apply_quality_to_batch(
            batch,
            columns,
            quality_cfg,
            rng,
            tracker,
            sqlite_strict=sqlite_strict,
        )
        generated += current_batch_size
        yield batch
