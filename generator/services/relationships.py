"""
Memory-efficient foreign key reference provider for relational datasets
and extended CSV datasets.
"""

import csv
import random
from pathlib import Path
from typing import Any


class ForeignKeyProvider:
    """
    Provides valid parent primary-key values for foreign key columns without
    loading millions of keys into memory when predictable IDs are used.
    """

    def __init__(self) -> None:
        # table_name -> {"mode": "prefix", "prefix": str, "count": int, "width": int}
        # or {"mode": "list", "values": list[Any]}
        self._sources: dict[tuple[str, str], dict[str, Any]] = {}

    def register_predictable_unique_id(
        self,
        table_name: str,
        column_name: str,
        prefix: str,
        row_count: int,
    ) -> None:
        width = max(5, len(str(row_count)))
        self._sources[(table_name, column_name)] = {
            "mode": "prefix",
            "prefix": prefix,
            "count": row_count,
            "width": width,
        }

    def register_values(
        self,
        table_name: str,
        column_name: str,
        values: list[Any],
    ) -> None:
        self._sources[(table_name, column_name)] = {
            "mode": "list",
            "values": values,
        }

    def register_from_csv(
        self,
        table_name: str,
        column_name: str,
        csv_path: Path,
    ) -> list[Any]:
        values: list[Any] = []
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                val = row.get(column_name)
                if val not in (None, ""):
                    values.append(val)
        if not values:
            raise ValueError(
                f"No non-empty values found in column '{column_name}' of uploaded CSV."
            )
        self.register_values(table_name, column_name, values)
        return values

    def has_source(self, table_name: str, column_name: str) -> bool:
        return (table_name, column_name) in self._sources

    def sample_fk(
        self,
        table_name: str,
        column_name: str,
        rng: random.Random,
        broken_pct: float = 0.0,
    ) -> Any:
        if broken_pct > 0 and rng.random() * 100.0 < broken_pct:
            return f"BROKEN-FK-{rng.randint(10000, 99999)}"

        src = self._sources.get((table_name, column_name))
        if not src:
            raise KeyError(
                f"Foreign key source '{table_name}.{column_name}' is not registered."
            )

        if src["mode"] == "prefix":
            idx = rng.randint(1, src["count"])
            return f"{src['prefix']}{idx:0{src['width']}d}"

        values = src["values"]
        return values[rng.randrange(len(values))]
