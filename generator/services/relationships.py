"""
Memory-efficient foreign key reference provider for relational datasets
and extended CSV datasets.

- Predictable sequential IDs (unique_id) use an O(1) descriptor (prefix, count, width).
- Arbitrary ID sets (UUIDs, emails, uploaded CSVs) use a disk-backed temporary
  SQLite lookup table so millions of IDs are never held in Python RAM.
"""

import csv
import random
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Iterable


class ForeignKeyProvider:
    """Provides valid parent primary-key values with O(1) RAM overhead."""

    def __init__(self, work_dir: Path | None = None) -> None:
        self._work_dir = work_dir
        self._sources: dict[tuple[str, str], dict[str, Any]] = {}
        self._db_path: Path | None = None
        self._conn: sqlite3.Connection | None = None
        self._table_counter = 0

    def _ensure_db(self) -> sqlite3.Connection:
        if self._conn is None:
            if self._work_dir is not None:
                self._work_dir.mkdir(parents=True, exist_ok=True)
                self._db_path = self._work_dir / "_fk_lookup.sqlite3"
            else:
                fd, tmp = tempfile.mkstemp(prefix="df_fk_", suffix=".sqlite3")
                import os
                os.close(fd)
                self._db_path = Path(tmp)
            self._conn = sqlite3.connect(self._db_path)
            self._conn.execute("PRAGMA synchronous = OFF;")
            self._conn.execute("PRAGMA journal_mode = MEMORY;")
        return self._conn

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

    def create_disk_source(self, table_name: str, column_name: str) -> str:
        conn = self._ensure_db()
        self._table_counter += 1
        lookup_tbl = f"fk_src_{self._table_counter}"
        conn.execute(
            f'CREATE TABLE "{lookup_tbl}" (seq INTEGER PRIMARY KEY AUTOINCREMENT, val TEXT NOT NULL);'
        )
        self._sources[(table_name, column_name)] = {
            "mode": "sqlite",
            "lookup_table": lookup_tbl,
            "count": 0,
        }
        return lookup_tbl

    def append_disk_values(
        self,
        table_name: str,
        column_name: str,
        values: Iterable[Any],
    ) -> int:
        src = self._sources[(table_name, column_name)]
        lookup_tbl = src["lookup_table"]
        conn = self._ensure_db()
        rows = [(str(v),) for v in values if v not in (None, "")]
        if rows:
            with conn:
                conn.executemany(
                    f'INSERT INTO "{lookup_tbl}" (val) VALUES (?);',
                    rows,
                )
            src["count"] += len(rows)
        return src["count"]

    def register_values(
        self,
        table_name: str,
        column_name: str,
        values: list[Any],
    ) -> None:
        self.create_disk_source(table_name, column_name)
        self.append_disk_values(table_name, column_name, values)

    def register_from_csv(
        self,
        table_name: str,
        column_name: str,
        csv_path: Path,
        batch_size: int = 10_000,
    ) -> int:
        self.create_disk_source(table_name, column_name)
        buf: list[str] = []
        total = 0
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                val = row.get(column_name)
                if val not in (None, ""):
                    buf.append(str(val))
                    if len(buf) >= batch_size:
                        total = self.append_disk_values(table_name, column_name, buf)
                        buf.clear()
            if buf:
                total = self.append_disk_values(table_name, column_name, buf)
        if total == 0:
            raise ValueError(
                f"No non-empty values found in column '{column_name}' of uploaded CSV."
            )
        return total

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

        if src["count"] <= 0:
            raise ValueError(f"Foreign key source '{table_name}.{column_name}' is empty.")

        seq_id = rng.randint(1, src["count"])
        row = self._conn.execute(
            f'SELECT val FROM "{src["lookup_table"]}" WHERE seq = ?;',
            (seq_id,),
        ).fetchone()
        return row[0] if row else None

    def register_entity_metadata_schema(self, table_name: str, pk_column: str) -> None:
        """Create a disk-backed JSON metadata table for parent entities (O(1) RAM)."""
        conn = self._ensure_db()
        meta_tbl = f"meta_{table_name}"
        conn.execute(
            f'CREATE TABLE IF NOT EXISTS "{meta_tbl}" (pk TEXT PRIMARY KEY, payload TEXT NOT NULL);'
        )
        self._sources[(table_name, "__meta__")] = {
            "mode": "meta",
            "meta_table": meta_tbl,
            "pk_column": pk_column,
        }

    def append_entity_metadata(self, table_name: str, items: list[tuple[str, str]]) -> None:
        src = self._sources.get((table_name, "__meta__"))
        if not src or not items:
            return
        conn = self._ensure_db()
        with conn:
            conn.executemany(
                f'INSERT OR REPLACE INTO "{src["meta_table"]}" (pk, payload) VALUES (?, ?);',
                items,
            )

    def get_entity_metadata_batch(
        self,
        table_name: str,
        pk_values: Iterable[Any],
    ) -> dict[str, dict[str, Any]]:
        import json as _json

        src = self._sources.get((table_name, "__meta__"))
        if not src or self._conn is None:
            return {}
        unique_pks = list({str(v) for v in pk_values if v is not None})
        if not unique_pks:
            return {}
        result: dict[str, dict[str, Any]] = {}
        chunk_size = 500
        for i in range(0, len(unique_pks), chunk_size):
            chunk = unique_pks[i : i + chunk_size]
            placeholders = ",".join("?" for _ in chunk)
            rows = self._conn.execute(
                f'SELECT pk, payload FROM "{src["meta_table"]}" WHERE pk IN ({placeholders});',
                chunk,
            ).fetchall()
            for pk_val, payload_str in rows:
                try:
                    result[str(pk_val)] = _json.loads(payload_str)
                except Exception:
                    pass
        return result

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if self._db_path is not None and self._db_path.exists():
            try:
                self._db_path.unlink(missing_ok=True)
            except Exception:
                pass
            self._db_path = None
