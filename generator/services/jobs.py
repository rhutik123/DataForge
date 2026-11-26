"""
Background job execution service for DataForge.
"""

import csv
import logging
import random
import re
from pathlib import Path
from typing import Any

from django.conf import settings
from django.utils import timezone
from faker import Faker

from generator.models import GenerationJob
from .exports import get_exporter, write_data_dictionary
from .generation import generate_table_batches
from .quality import QualityTracker
from .relationships import ForeignKeyProvider
from .validation import check_disk_space

logger = logging.getLogger(__name__)


class JobCancelledError(Exception):
    """Raised when a running generation job is cancelled by the user."""


def _slugify_filename(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip()).strip("_")
    return slug[:60] or "dataset"


def _compute_batch_size(total_columns: int) -> int:
    default_bs = getattr(settings, "DATAFORGE_DEFAULT_BATCH_SIZE", 25_000)
    # Scale down batch size slightly for very wide tables to keep memory bounded
    if total_columns <= 10:
        return default_bs
    scaled = max(2000, int(default_bs * (10 / total_columns)))
    return scaled


def _collect_fk_targets(tables: list[dict[str, Any]]) -> dict[str, set[str]]:
    targets: dict[str, set[str]] = {}
    for t in tables:
        for col in t["columns"]:
            if col["type"] == "foreign_key":
                targets.setdefault(col["ref_table"], set()).add(col["ref_column"])
    return targets


def _stream_external_csv_table(
    table_cfg: dict[str, Any],
    batch_size: int,
    fk_provider: ForeignKeyProvider,
    fk_targets: set[str],
):
    source_path = Path(table_cfg["source_file"])
    if not source_path.exists():
        raise FileNotFoundError("Uploaded source CSV file is no longer available.")

    collected: dict[str, list[Any]] = {c: [] for c in fk_targets}
    col_names = [c["name"] for c in table_cfg["columns"]]

    with open(source_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        batch: list[dict[str, Any]] = []
        for raw_row in reader:
            row = {cname: raw_row.get(cname, "") for cname in col_names}
            for target_col in fk_targets:
                val = row.get(target_col)
                if val not in (None, ""):
                    collected[target_col].append(val)
            batch.append(row)
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    for cname, vals in collected.items():
        if not vals:
            raise ValueError(
                f"No non-empty values found in ID column '{cname}' of uploaded CSV."
            )
        fk_provider.register_values(table_cfg["name"], cname, vals)


def execute_generation_job(job: GenerationJob) -> None:
    """
    Execute a queued GenerationJob using streaming batch generation and export.
    Updates progress in the database and respects cancellation requests.
    """
    config = job.configuration
    tables = config.get("tables", [])
    output_format = job.output_format
    locale = config.get("locale", "en_US")
    quality_cfg = config.get("quality", {})

    has_space, free_mb = check_disk_space()
    if not has_space:
        job.status = "failed"
        job.error_message = (
            f"Insufficient disk space ({free_mb:.1f} MB free). "
            "Please free disk space before generating datasets."
        )
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at"])
        return

    rng = random.Random(job.seed)
    faker = Faker(locale)
    faker.seed_instance(job.seed)

    fk_provider = ForeignKeyProvider()
    fk_targets = _collect_fk_targets(tables)
    tracker = QualityTracker(quality_cfg)

    max_cols = max((len(t["columns"]) for t in tables), default=1)
    batch_size = _compute_batch_size(max_cols)

    output_dir = settings.DATAFORGE_GENERATED_DIR / str(job.id)
    output_dir.mkdir(parents=True, exist_ok=True)
    base_name = _slugify_filename(job.dataset_name)

    exporter = get_exporter(output_format, output_dir, base_name, tables)
    preview_tables: dict[str, dict[str, Any]] = {}
    processed = 0
    total_rows = max(1, job.total_rows)

    try:
        for table_cfg in tables:
            tname = table_cfg["name"]
            exporter.start_table(table_cfg)
            preview_rows: list[dict[str, Any]] = []
            actual_table_rows = 0

            if table_cfg.get("is_external"):
                batch_iter = _stream_external_csv_table(
                    table_cfg=table_cfg,
                    batch_size=batch_size,
                    fk_provider=fk_provider,
                    fk_targets=fk_targets.get(tname, set()),
                )
            else:
                batch_iter = generate_table_batches(
                    table_cfg=table_cfg,
                    batch_size=batch_size,
                    rng=rng,
                    faker=faker,
                    fk_provider=fk_provider,
                    quality_cfg=quality_cfg,
                    tracker=tracker,
                    collect_fk_columns=fk_targets.get(tname, set()),
                )

            for batch in batch_iter:
                # Check cancellation before writing next batch
                job.refresh_from_db(fields=["cancel_requested"])
                if job.cancel_requested:
                    raise JobCancelledError("Job cancelled by user.")

                exporter.write_batch(table_cfg, batch)

                if len(preview_rows) < 100:
                    needed = 100 - len(preview_rows)
                    preview_rows.extend(batch[:needed])

                actual_table_rows += len(batch)
                processed += len(batch)
                pct = min(99.0, round((processed / total_rows) * 100.0, 1))
                GenerationJob.objects.filter(id=job.id).update(
                    processed_rows=processed,
                    progress_percentage=pct,
                )

            exporter.finish_table(table_cfg)
            preview_tables[tname] = {
                "columns": [c["name"] for c in table_cfg["columns"]],
                "rows": preview_rows,
                "actual_row_count": actual_table_rows,
            }

        out_path = exporter.close()
        dict_path = write_data_dictionary(
            config,
            output_dir / f"{base_name}_data_dictionary.csv",
        )

        rel_out = str(out_path.relative_to(settings.MEDIA_ROOT))
        rel_dict = str(dict_path.relative_to(settings.MEDIA_ROOT))
        file_size = out_path.stat().st_size if out_path.exists() else 0

        job.status = "completed"
        job.progress_percentage = 100.0
        job.processed_rows = processed
        job.file_path = rel_out
        job.file_size_bytes = file_size
        job.data_dictionary_path = rel_dict
        job.preview_json = {
            "tables": preview_tables,
            "export_notes": exporter.notes,
        }
        job.quality_summary = tracker.to_summary()
        job.completed_at = timezone.now()
        job.save()

    except JobCancelledError:
        exporter.abort_cleanup()
        job.status = "cancelled"
        job.error_message = "Generation was cancelled by the user."
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at"])

    except Exception as exc:
        logger.exception("Generation job %s failed", job.id)
        exporter.abort_cleanup()
        job.status = "failed"
        job.error_message = f"Generation failed: {exc}"
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_message", "completed_at"])
