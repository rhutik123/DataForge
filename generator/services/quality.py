"""
Configurable data-quality error injection for data-cleaning practice.
Operates on batches in-place/streaming without loading full datasets.
"""

import random
from typing import Any


class QualityTracker:
    """Tracks counts of injected data-quality anomalies across batches."""

    def __init__(self, quality_cfg: dict[str, Any]) -> None:
        self.cfg = quality_cfg or {}
        self.counts: dict[str, int] = {
            "missing_values": 0,
            "duplicate_rows": 0,
            "numeric_outliers": 0,
            "inconsistent_formatting": 0,
            "unexpected_whitespace": 0,
            "invalid_emails": 0,
            "broken_foreign_keys": 0,
        }

    def to_summary(self) -> dict[str, Any]:
        return {
            "settings": {
                "missing_pct": self.cfg.get("missing_pct", 0.0),
                "duplicate_pct": self.cfg.get("duplicate_pct", 0.0),
                "outlier_pct": self.cfg.get("outlier_pct", 0.0),
                "inconsistent_case_pct": self.cfg.get("inconsistent_case_pct", 0.0),
                "whitespace_pct": self.cfg.get("whitespace_pct", 0.0),
                "invalid_email_pct": self.cfg.get("invalid_email_pct", 0.0),
                "broken_fk_pct": self.cfg.get("broken_fk_pct", 0.0),
                "allow_corrupt_keys": self.cfg.get("allow_corrupt_keys", False),
            },
            "applied_counts": dict(self.counts),
        }


def apply_quality_to_batch(
    batch: list[dict[str, Any]],
    columns: list[dict[str, Any]],
    quality_cfg: dict[str, Any],
    rng: random.Random,
    tracker: QualityTracker,
) -> list[dict[str, Any]]:
    """Apply configured data-quality anomalies to a batch of rows."""
    if not batch or not quality_cfg:
        return batch

    missing_pct = float(quality_cfg.get("missing_pct", 0.0) or 0.0)
    duplicate_pct = float(quality_cfg.get("duplicate_pct", 0.0) or 0.0)
    outlier_pct = float(quality_cfg.get("outlier_pct", 0.0) or 0.0)
    case_pct = float(quality_cfg.get("inconsistent_case_pct", 0.0) or 0.0)
    whitespace_pct = float(quality_cfg.get("whitespace_pct", 0.0) or 0.0)
    email_pct = float(quality_cfg.get("invalid_email_pct", 0.0) or 0.0)

    if not any([missing_pct, duplicate_pct, outlier_pct, case_pct, whitespace_pct, email_pct]):
        return batch

    allow_corrupt_keys = bool(quality_cfg.get("allow_corrupt_keys", False))
    target_set = set(quality_cfg.get("target_columns") or [])

    eligible_cols = []
    for col in columns:
        if not allow_corrupt_keys and (
            col.get("is_primary_key") or col.get("type") == "foreign_key"
        ):
            continue
        if target_set and col["name"] not in target_set:
            continue
        eligible_cols.append(col)

    for row in batch:
        for col in eligible_cols:
            cname = col["name"]
            ctype = col["type"]
            val = row.get(cname)
            if val is None:
                continue

            if missing_pct > 0 and rng.random() * 100.0 < missing_pct:
                row[cname] = None
                tracker.counts["missing_values"] += 1
                continue

            if outlier_pct > 0 and ctype in ("integer", "decimal", "percentage"):
                if rng.random() * 100.0 < outlier_pct:
                    factor = rng.choice([-1, 1]) * rng.uniform(5.0, 15.0)
                    if ctype == "integer":
                        row[cname] = int(round((float(val) or 10.0) * factor))
                    else:
                        dec = int(col.get("decimal_places", 2))
                        row[cname] = round((float(val) or 10.0) * factor, dec)
                    tracker.counts["numeric_outliers"] += 1
                    continue

            if email_pct > 0 and ctype == "email":
                if rng.random() * 100.0 < email_pct:
                    s = str(val)
                    row[cname] = s.replace("@", "_at_") if "@" in s else "invalid-email"
                    tracker.counts["invalid_emails"] += 1
                    continue

            if case_pct > 0 and ctype in ("text", "categorical") and isinstance(val, str):
                if rng.random() * 100.0 < case_pct:
                    mode = rng.randint(0, 2)
                    if mode == 0:
                        row[cname] = val.upper()
                    elif mode == 1:
                        row[cname] = val.lower()
                    else:
                        row[cname] = val.title()
                    tracker.counts["inconsistent_formatting"] += 1

            if whitespace_pct > 0 and isinstance(row.get(cname), str):
                if rng.random() * 100.0 < whitespace_pct:
                    row[cname] = f"  {row[cname]}  "
                    tracker.counts["unexpected_whitespace"] += 1

    if duplicate_pct > 0 and len(batch) > 0:
        dup_count = int(round(len(batch) * (duplicate_pct / 100.0)))
        if dup_count > 0:
            dups = [dict(batch[rng.randrange(len(batch))]) for _ in range(dup_count)]
            batch.extend(dups)
            tracker.counts["duplicate_rows"] += dup_count

    return batch
