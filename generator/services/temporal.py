"""
Reusable temporal consistency engine:
1. Declarative conditional date/timestamp generation rules.
2. Reusable TemporalValidator producing measured per-dataset validation reports.
"""

import random
from datetime import date, datetime, timedelta
from typing import Any


BILLING_CYCLE_DAYS = {
    "monthly": 30,
    "quarterly": 90,
    "half-yearly": 180,
    "half_yearly": 180,
    "yearly": 365,
    "annual": 365,
}


def parse_date_safe(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(s[:19], fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_datetime_safe(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day)
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None


def _clamp_date(d: date, min_d: date | None, max_d: date | None) -> date:
    if min_d and d < min_d:
        d = min_d
    if max_d and d > max_d:
        d = max_d
    return d


def generate_temporal_value(
    col: dict[str, Any],
    row: dict[str, Any],
    rng: random.Random,
    parent_attrs: dict[str, dict[str, Any]] | None = None,
) -> Any | None:
    """
    Generate a date/datetime/duration value respecting declarative temporal rules.
    Returns None if no temporal rule is present on the column.
    """
    rule = col.get("rule")
    if not isinstance(rule, dict):
        return None

    rtype = rule.get("type")
    parent_attrs = parent_attrs or {}

    global_start = parse_date_safe(col.get("start_date")) or date(2020, 1, 1)
    global_end = parse_date_safe(col.get("end_date")) or date(2026, 11, 26)

    if rtype == "date_after":
        src_col = rule.get("source")
        base_d = parse_date_safe(row.get(src_col))
        if base_d is None:
            return None
        min_days = int(rule.get("min_days", 0))
        max_days = int(rule.get("max_days", 180))
        lo = base_d + timedelta(days=min_days)
        hi = min(global_end, base_d + timedelta(days=max_days))
        if hi < lo:
            hi = lo
        chosen = lo + timedelta(days=rng.randint(0, max(0, (hi - lo).days)))
        return chosen.isoformat()

    if rtype == "date_after_fk":
        fk_col = rule.get("fk_column")
        ref_date_col = rule.get("ref_date_column")
        p_data = parent_attrs.get(fk_col, {})
        base_d = parse_date_safe(p_data.get(ref_date_col)) or global_start
        min_days = int(rule.get("min_days", 0))
        max_days = int(rule.get("max_days", 365))
        lo = max(global_start, base_d + timedelta(days=min_days))
        hi = min(global_end, lo + timedelta(days=max_days))
        if hi < lo:
            hi = lo
        chosen = lo + timedelta(days=rng.randint(0, max(0, (hi - lo).days)))
        return chosen.isoformat()

    if rtype == "date_after_multiple_fk":
        # e.g. watch_date or review_date >= max(subscriber.signup, content.release)
        refs = rule.get("refs", [])
        floor_d = global_start
        for ref in refs:
            p_data = parent_attrs.get(ref.get("fk_column"), {})
            d = parse_date_safe(p_data.get(ref.get("date_column")))
            if d and d > floor_d:
                floor_d = d
        min_days = int(rule.get("min_days", 0))
        max_days = int(rule.get("max_days", 365))
        lo = floor_d + timedelta(days=min_days)
        hi = min(global_end, lo + timedelta(days=max_days))
        if hi < lo:
            hi = lo
        chosen = lo + timedelta(days=rng.randint(0, max(0, (hi - lo).days)))
        return chosen.isoformat()

    if rtype == "trial_start":
        sub_start = parse_date_safe(row.get(rule.get("start_col", "subscription_start_date")))
        if sub_start is None:
            return None
        has_trial = rng.random() < float(rule.get("trial_prob", 0.55))
        if not has_trial:
            return None
        return sub_start.isoformat()

    if rtype == "trial_end":
        t_start = parse_date_safe(row.get(rule.get("trial_start_col", "trial_start_date")))
        if t_start is None:
            return None
        trial_days = rng.choice([7, 14, 30])
        return (t_start + timedelta(days=trial_days)).isoformat()

    if rtype == "billing_end_date":
        sub_start = parse_date_safe(row.get(rule.get("start_col", "subscription_start_date")))
        if sub_start is None:
            return None
        cycle_raw = str(row.get(rule.get("cycle_col", "billing_cycle")) or "Monthly").lower()
        cycle_days = BILLING_CYCLE_DAYS.get(cycle_raw, 30)
        periods = rng.randint(1, int(rule.get("max_periods", 12)))
        end_d = sub_start + timedelta(days=cycle_days * periods)
        return end_d.isoformat()

    if rtype == "renewal_date":
        status = str(row.get(rule.get("status_col", "subscription_status")) or "Active")
        if status in ("Cancelled", "Expired"):
            return None
        sub_end = parse_date_safe(row.get(rule.get("end_col", "subscription_end_date")))
        if sub_end is None:
            return None
        return sub_end.isoformat()

    if rtype == "conditional_cancel_date":
        status = str(row.get(rule.get("status_col", "subscription_status")) or "Active")
        cancel_statuses = set(rule.get("cancel_statuses", ["Cancelled", "Churned"]))
        if status not in cancel_statuses:
            return None
        sub_start = parse_date_safe(row.get(rule.get("start_col", "subscription_start_date")))
        sub_end = parse_date_safe(row.get(rule.get("end_col", "subscription_end_date")))
        if sub_start is None:
            return None
        hi = sub_end if (sub_end and sub_end >= sub_start) else sub_start + timedelta(days=30)
        span = max(0, (hi - sub_start).days)
        chosen = sub_start + timedelta(days=rng.randint(0, span))
        return chosen.isoformat()

    if rtype == "subscription_duration_days":
        sub_start = parse_date_safe(row.get(rule.get("start_col", "subscription_start_date")))
        cancel_d = parse_date_safe(row.get(rule.get("cancel_col", "cancellation_date")))
        sub_end = parse_date_safe(row.get(rule.get("end_col", "subscription_end_date")))
        effective_end = cancel_d or sub_end
        if sub_start and effective_end:
            return max(1, (effective_end - sub_start).days)
        return 30

    if rtype == "payment_date":
        fk_col = rule.get("fk_column", "subscription_id")
        p_data = parent_attrs.get(fk_col, {})
        sub_start = parse_date_safe(p_data.get("subscription_start_date")) or global_start
        sub_end = parse_date_safe(p_data.get("subscription_end_date")) or global_end
        if sub_end < sub_start:
            sub_end = sub_start
        span = max(0, (sub_end - sub_start).days)
        chosen = sub_start + timedelta(days=rng.randint(0, span))
        return chosen.isoformat()

    if rtype == "watch_start_timestamp":
        # Respect subscriber signup and content release dates, plus realistic evening/weekend weights
        floor_d = global_start
        for ref in rule.get("refs", []):
            p_data = parent_attrs.get(ref.get("fk_column"), {})
            d = parse_date_safe(p_data.get(ref.get("date_column")))
            if d and d > floor_d:
                floor_d = d
        hi_d = max(floor_d, global_end)
        span_days = max(0, (hi_d - floor_d).days)
        chosen_d = floor_d + timedelta(days=rng.randint(0, span_days))
        # Evening peak hours (18:00-23:00) weighted higher
        hours = list(range(24))
        weights = [2, 1, 1, 1, 1, 1, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 6, 9, 12, 14, 14, 10, 5]
        hr = rng.choices(hours, weights=weights, k=1)[0]
        minute = rng.randint(0, 59)
        sec = rng.randint(0, 59)
        dt = datetime(chosen_d.year, chosen_d.month, chosen_d.day, hr, minute, sec)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    if rtype == "watch_end_timestamp":
        start_dt = parse_datetime_safe(row.get(rule.get("start_col", "watch_start_time")))
        dur_min = row.get(rule.get("duration_col", "watch_duration_minutes"))
        if start_dt is None:
            return None
        mins = max(1, int(dur_min or 15))
        end_dt = start_dt + timedelta(minutes=mins)
        return end_dt.strftime("%Y-%m-%d %H:%M:%S")

    return None


class TemporalValidator:
    """
    Validates generated rows against temporal ordering and cross-table date rules.
    Counts actual checked records and actual violations (never fabricated).
    """

    def __init__(self, tables: list[dict[str, Any]]) -> None:
        self.records_checked = 0
        self.checks: dict[str, int] = {}
        self.violations: dict[str, int] = {}
        self._table_rules: dict[str, list[dict[str, Any]]] = {}

        for t in tables:
            tname = t["name"]
            rules = []
            for col in t.get("columns", []):
                r = col.get("rule")
                if isinstance(r, dict) and r.get("type") in (
                    "date_after",
                    "date_after_fk",
                    "date_after_multiple_fk",
                    "billing_end_date",
                    "conditional_cancel_date",
                    "payment_date",
                    "watch_start_timestamp",
                    "watch_end_timestamp",
                ):
                    rules.append({"target": col["name"], **r})
            if rules:
                self._table_rules[tname] = rules

    def validate_batch(
        self,
        table_name: str,
        batch: list[dict[str, Any]],
        parent_lookup: dict[str, dict[str, dict[str, Any]]] | None = None,
    ) -> None:
        rules = self._table_rules.get(table_name)
        if not rules:
            return

        parent_lookup = parent_lookup or {}

        for row in batch:
            self.records_checked += 1
            for r in rules:
                rtype = r["type"]
                tgt = r["target"]
                tgt_val = row.get(tgt)

                if rtype == "date_after":
                    key = f"{table_name}.{r['source']} <= {tgt}"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    d1 = parse_date_safe(row.get(r["source"]))
                    d2 = parse_date_safe(tgt_val)
                    if d1 and d2 and d2 < d1:
                        self.violations[key] = self.violations.get(key, 0) + 1

                elif rtype == "billing_end_date":
                    key = f"{table_name}.{r.get('start_col', 'subscription_start_date')} <= {tgt}"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    d1 = parse_date_safe(row.get(r.get("start_col", "subscription_start_date")))
                    d2 = parse_date_safe(tgt_val)
                    if d1 and d2 and d2 < d1:
                        self.violations[key] = self.violations.get(key, 0) + 1

                elif rtype == "conditional_cancel_date":
                    key = f"{table_name}.valid_cancellation_date"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    d1 = parse_date_safe(row.get(r.get("start_col", "subscription_start_date")))
                    dc = parse_date_safe(tgt_val)
                    if d1 and dc and dc < d1:
                        self.violations[key] = self.violations.get(key, 0) + 1

                elif rtype == "watch_end_timestamp":
                    key = f"{table_name}.watch_start <= watch_end"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    t1 = parse_datetime_safe(row.get(r.get("start_col", "watch_start_time")))
                    t2 = parse_datetime_safe(tgt_val)
                    if t1 and t2 and t2 < t1:
                        self.violations[key] = self.violations.get(key, 0) + 1

                elif rtype == "date_after_fk":
                    fk_col = r["fk_column"]
                    ref_col = r["ref_date_column"]
                    fk_val = row.get(fk_col)
                    p_row = parent_lookup.get(fk_col, {}).get(str(fk_val), {})
                    d1 = parse_date_safe(p_row.get(ref_col))
                    d2 = parse_date_safe(tgt_val)
                    key = f"{table_name}.{ref_col} <= {tgt}"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    if d1 and d2 and d2 < d1:
                        self.violations[key] = self.violations.get(key, 0) + 1

                elif rtype == "payment_date":
                    fk_col = r.get("fk_column", "subscription_id")
                    fk_val = row.get(fk_col)
                    p_row = parent_lookup.get(fk_col, {}).get(str(fk_val), {})
                    d1 = parse_date_safe(p_row.get("subscription_start_date"))
                    d2 = parse_date_safe(tgt_val)
                    key = f"{table_name}.subscription_start <= {tgt}"
                    self.checks[key] = self.checks.get(key, 0) + 1
                    if d1 and d2 and d2 < d1:
                        self.violations[key] = self.violations.get(key, 0) + 1

    def to_report(self) -> dict[str, Any]:
        total_violations = sum(self.violations.values())
        return {
            "records_checked": self.records_checked,
            "total_violations": total_violations,
            "checks": dict(self.checks),
            "violations_by_rule": dict(self.violations),
        }
