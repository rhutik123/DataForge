"""
Streaming and batch-oriented export writers for CSV, XLSX, JSON, JSONL, SQLite,
and Data Dictionary CSV.
"""

import csv
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from openpyxl import Workbook

EXCEL_MAX_ROWS_PER_SHEET = 1_048_576


def _safe_sheet_title(base: str, suffix: str = "") -> str:
    max_base = 31 - len(suffix)
    return f"{base[:max_base]}{suffix}"


def _sqlite_col_type(col_type: str) -> str:
    if col_type in ("integer", "boolean"):
        return "INTEGER"
    if col_type in ("decimal", "percentage"):
        return "REAL"
    return "TEXT"


def _format_cell_for_text_export(val: Any) -> Any:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "True" if val else "False"
    return val


class BaseExporter:
    def __init__(self, output_dir: Path, base_name: str, tables: list[dict[str, Any]]) -> None:
        self.output_dir = output_dir
        self.base_name = base_name
        self.tables = tables
        self.is_multi = len(tables) > 1
        self.notes: list[str] = []
        self.output_path: Path | None = None

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        raise NotImplementedError

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        raise NotImplementedError

    def finish_table(self, table_cfg: dict[str, Any]) -> None:
        pass

    def close(self) -> Path:
        raise NotImplementedError

    def abort_cleanup(self) -> None:
        if self.output_path and self.output_path.exists():
            self.output_path.unlink(missing_ok=True)


class CsvExporter(BaseExporter):
    def __init__(self, output_dir: Path, base_name: str, tables: list[dict[str, Any]]) -> None:
        super().__init__(output_dir, base_name, tables)
        self._tmp_dir = output_dir / f"{base_name}_csv_tmp"
        self._file = None
        self._writer = None
        self._created_files: list[Path] = []
        if self.is_multi:
            self._tmp_dir.mkdir(parents=True, exist_ok=True)
            self.output_path = output_dir / f"{base_name}.zip"
        else:
            self.output_path = output_dir / f"{base_name}.csv"

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        target = (
            self._tmp_dir / f"{table_cfg['name']}.csv"
            if self.is_multi
            else self.output_path
        )
        self._created_files.append(target)
        self._file = open(target, "w", encoding="utf-8", newline="")
        self._writer = csv.writer(self._file)
        headers = [c["name"] for c in table_cfg["columns"]]
        self._writer.writerow(headers)

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        col_names = [c["name"] for c in table_cfg["columns"]]
        rows = [
            [_format_cell_for_text_export(row.get(cname)) for cname in col_names]
            for row in batch
        ]
        self._writer.writerows(rows)

    def finish_table(self, table_cfg: dict[str, Any]) -> None:
        if self._file:
            self._file.close()
            self._file = None
            self._writer = None

    def close(self) -> Path:
        if self._file:
            self._file.close()
            self._file = None
        if self.is_multi:
            with zipfile.ZipFile(self.output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fpath in self._created_files:
                    zf.write(fpath, arcname=fpath.name)
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
        return self.output_path

    def abort_cleanup(self) -> None:
        if self._file:
            self._file.close()
            self._file = None
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        super().abort_cleanup()


class XlsxExporter(BaseExporter):
    def __init__(
        self,
        output_dir: Path,
        base_name: str,
        tables: list[dict[str, Any]],
        max_rows_per_sheet: int = EXCEL_MAX_ROWS_PER_SHEET,
    ) -> None:
        super().__init__(output_dir, base_name, tables)
        self.max_rows_per_sheet = max_rows_per_sheet
        self.output_path = output_dir / f"{base_name}.xlsx"
        self._wb = Workbook(write_only=True)
        self._ws = None
        self._rows_in_sheet = 0
        self._sheet_part = 1
        self._headers: list[str] = []

    def _open_new_sheet(self, table_name: str) -> None:
        suffix = "" if self._sheet_part == 1 else f"_p{self._sheet_part}"
        title = _safe_sheet_title(table_name, suffix)
        self._ws = self._wb.create_sheet(title=title)
        self._ws.append(self._headers)
        self._rows_in_sheet = 1  # includes header row

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        self._headers = [c["name"] for c in table_cfg["columns"]]
        self._sheet_part = 1
        self._open_new_sheet(table_cfg["name"])

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        col_names = self._headers
        for row in batch:
            if self._rows_in_sheet >= self.max_rows_per_sheet:
                self._sheet_part += 1
                self._open_new_sheet(table_cfg["name"])
                if self._sheet_part == 2:
                    self.notes.append(
                        f"Table '{table_cfg['name']}' exceeded {self.max_rows_per_sheet:,} "
                        "rows per Excel worksheet and was automatically split across multiple sheets."
                    )
            self._ws.append([row.get(cname) for cname in col_names])
            self._rows_in_sheet += 1

    def close(self) -> Path:
        self._wb.save(self.output_path)
        return self.output_path

    def abort_cleanup(self) -> None:
        try:
            self._wb.close()
        except Exception:
            pass
        super().abort_cleanup()


class JsonExporter(BaseExporter):
    def __init__(self, output_dir: Path, base_name: str, tables: list[dict[str, Any]]) -> None:
        super().__init__(output_dir, base_name, tables)
        self.output_path = output_dir / f"{base_name}.json"
        self._file = open(self.output_path, "w", encoding="utf-8")
        self._first_table = True
        self._first_row = True
        if self.is_multi:
            self._file.write("{\n")
        else:
            self._file.write("[\n")

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        self._first_row = True
        if self.is_multi:
            if not self._first_table:
                self._file.write(",\n")
            self._first_table = False
            self._file.write(f'  "{table_cfg["name"]}": [\n')

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        indent = "    " if self.is_multi else "  "
        for row in batch:
            if not self._first_row:
                self._file.write(",\n")
            self._first_row = False
            self._file.write(f"{indent}{json.dumps(row, ensure_ascii=False)}")

    def finish_table(self, table_cfg: dict[str, Any]) -> None:
        if self.is_multi:
            self._file.write("\n  ]")

    def close(self) -> Path:
        if self.is_multi:
            self._file.write("\n}\n")
        else:
            self._file.write("\n]\n")
        self._file.close()
        return self.output_path

    def abort_cleanup(self) -> None:
        try:
            self._file.close()
        except Exception:
            pass
        super().abort_cleanup()


class JsonlExporter(BaseExporter):
    def __init__(self, output_dir: Path, base_name: str, tables: list[dict[str, Any]]) -> None:
        super().__init__(output_dir, base_name, tables)
        self._tmp_dir = output_dir / f"{base_name}_jsonl_tmp"
        self._file = None
        self._created_files: list[Path] = []
        if self.is_multi:
            self._tmp_dir.mkdir(parents=True, exist_ok=True)
            self.output_path = output_dir / f"{base_name}_jsonl.zip"
        else:
            self.output_path = output_dir / f"{base_name}.jsonl"

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        target = (
            self._tmp_dir / f"{table_cfg['name']}.jsonl"
            if self.is_multi
            else self.output_path
        )
        self._created_files.append(target)
        self._file = open(target, "w", encoding="utf-8")

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        lines = [json.dumps(row, ensure_ascii=False) + "\n" for row in batch]
        self._file.writelines(lines)

    def finish_table(self, table_cfg: dict[str, Any]) -> None:
        if self._file:
            self._file.close()
            self._file = None

    def close(self) -> Path:
        if self._file:
            self._file.close()
            self._file = None
        if self.is_multi:
            with zipfile.ZipFile(self.output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fpath in self._created_files:
                    zf.write(fpath, arcname=fpath.name)
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
        return self.output_path

    def abort_cleanup(self) -> None:
        if self._file:
            self._file.close()
            self._file = None
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        super().abort_cleanup()


class SqliteExporter(BaseExporter):
    def __init__(
        self,
        output_dir: Path,
        base_name: str,
        tables: list[dict[str, Any]],
        skip_constraints: bool = False,
    ) -> None:
        super().__init__(output_dir, base_name, tables)
        self.skip_constraints = skip_constraints
        self.output_path = output_dir / f"{base_name}.sqlite3"
        if self.output_path.exists():
            self.output_path.unlink()
        self._conn = sqlite3.connect(self.output_path)
        self._conn.execute("PRAGMA foreign_keys = OFF;" if skip_constraints else "PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._insert_sql: str = ""
        self._col_names: list[str] = []
        if skip_constraints:
            self.notes.append(
                "SQLite constraints (PRIMARY KEY, FOREIGN KEY, NOT NULL) were disabled for this export "
                "due to intentional data-corruption settings."
            )

    def start_table(self, table_cfg: dict[str, Any]) -> None:
        tname = table_cfg["name"]
        col_defs: list[str] = []
        fk_defs: list[str] = []
        self._col_names = []

        for col in table_cfg["columns"]:
            cname = col["name"]
            self._col_names.append(cname)
            sql_type = _sqlite_col_type(col["type"])
            parts = [f'"{cname}" {sql_type}']
            if not self.skip_constraints:
                if col.get("is_primary_key"):
                    parts.append("PRIMARY KEY")
                elif col.get("unique"):
                    parts.append("UNIQUE")
                if not col.get("nullable") and not col.get("is_primary_key"):
                    parts.append("NOT NULL")
            col_defs.append(" ".join(parts))

            if not self.skip_constraints and col["type"] == "foreign_key":
                fk_defs.append(
                    f'FOREIGN KEY ("{cname}") REFERENCES "{col["ref_table"]}" ("{col["ref_column"]}")'
                )

        all_defs = ", ".join(col_defs + fk_defs)
        self._conn.execute(f'CREATE TABLE "{tname}" ({all_defs});')
        placeholders = ", ".join("?" for _ in self._col_names)
        cols_quoted = ", ".join(f'"{c}"' for c in self._col_names)
        self._insert_sql = f'INSERT INTO "{tname}" ({cols_quoted}) VALUES ({placeholders})'

    def write_batch(self, table_cfg: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        if not batch:
            return
        tuples = []
        for row in batch:
            vals = []
            for cname in self._col_names:
                v = row.get(cname)
                if isinstance(v, bool):
                    v = 1 if v else 0
                vals.append(v)
            tuples.append(tuple(vals))

        with self._conn:
            self._conn.executemany(self._insert_sql, tuples)

    def close(self) -> Path:
        self._conn.commit()
        if not self.skip_constraints:
            fk_issues = self._conn.execute("PRAGMA foreign_key_check;").fetchall()
            if fk_issues:
                self._conn.close()
                raise RuntimeError(
                    f"SQLite foreign_key_check failed with {len(fk_issues)} violation(s)."
                )
        self._conn.close()
        return self.output_path

    def abort_cleanup(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
        super().abort_cleanup()


def get_exporter(
    output_format: str,
    output_dir: Path,
    base_name: str,
    tables: list[dict[str, Any]],
    **kwargs: Any,
) -> BaseExporter:
    fmt = output_format.lower()
    if fmt == "csv":
        return CsvExporter(output_dir, base_name, tables)
    if fmt == "xlsx":
        return XlsxExporter(output_dir, base_name, tables, **kwargs)
    if fmt == "json":
        return JsonExporter(output_dir, base_name, tables)
    if fmt == "jsonl":
        return JsonlExporter(output_dir, base_name, tables)
    if fmt == "sqlite":
        return SqliteExporter(output_dir, base_name, tables, **kwargs)
    raise ValueError(f"Unsupported export format: {output_format}")


def write_data_dictionary(config: dict[str, Any], output_path: Path) -> Path:
    """Write a CSV data dictionary describing all tables, columns, and relationships."""
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "table_name",
            "column_name",
            "data_type",
            "nullable",
            "unique",
            "primary_key",
            "constraints",
            "relationship",
            "description",
        ])
        for table in config.get("tables", []):
            tname = table["name"]
            for col in table["columns"]:
                constraints = []
                if "min_value" in col and "max_value" in col:
                    constraints.append(f"range:[{col['min_value']}..{col['max_value']}]")
                if "start_date" in col and "end_date" in col:
                    constraints.append(f"dates:[{col['start_date']}..{col['end_date']}]")
                if "categories" in col:
                    constraints.append(f"values:{'|'.join(col['categories'][:8])}")
                rel = ""
                if col["type"] == "foreign_key":
                    rel = f"FK -> {col['ref_table']}.{col['ref_column']}"
                writer.writerow([
                    tname,
                    col["name"],
                    col["type"],
                    col.get("nullable", False),
                    col.get("unique", False),
                    col.get("is_primary_key", False),
                    "; ".join(constraints),
                    rel,
                    col.get("description", ""),
                ])
    return output_path
