import csv
import json
import random
import shutil
import uuid
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.db.models import Q, Sum
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .models import GenerationJob, SavedConfiguration, SavedSeed
from .services.schema import (
    RELATIONAL_PRESETS,
    TEMPLATE_REGISTRY,
    build_smart_schema,
    list_templates_by_domain,
)
from .services.validation import (
    SUPPORTED_COLUMN_TYPES,
    SUPPORTED_DISTRIBUTIONS,
    SUPPORTED_LOCALES,
    SUPPORTED_OUTPUT_FORMATS,
    SchemaValidationError,
    check_disk_space,
    validate_configuration,
    validate_identifier,
)
from .services.worker_health import get_worker_status


def _new_random_seed() -> int:
    return random.SystemRandom().randint(1, 2_147_483_647)


def _create_job_from_config(
    config: dict[str, Any],
    mode: str,
    saved_config: SavedConfiguration | None = None,
    uploaded_file_path: str = "",
) -> GenerationJob:
    validated = validate_configuration(config)
    has_space, free_mb = check_disk_space()
    if not has_space:
        raise SchemaValidationError(
            f"Insufficient disk space ({free_mb:.1f} MB free). Free up space before starting."
        )

    seed = validated["seed"] if validated["seed"] is not None else _new_random_seed()
    validated["seed"] = seed

    tables = validated["tables"]
    total_cols = sum(len(t["columns"]) for t in tables)

    return GenerationJob.objects.create(
        dataset_name=validated["dataset_name"],
        mode=mode,
        configuration=validated,
        saved_config=saved_config,
        seed=seed,
        status="queued",
        total_rows=validated["total_rows"],
        table_count=len(tables),
        column_count=total_cols,
        output_format=validated["output_format"],
        uploaded_file_path=uploaded_file_path,
    )


def _safe_media_path(rel_path: str) -> Path:
    if not rel_path:
        raise Http404("File not found.")
    media_root = Path(settings.MEDIA_ROOT).resolve()
    full_path = (media_root / rel_path).resolve()
    try:
        full_path.relative_to(media_root)
    except ValueError:
        raise Http404("File not found.")
    if not full_path.is_file():
        raise Http404("File not found.")
    return full_path


@require_GET
def dashboard(request: HttpRequest) -> HttpResponse:
    recent_jobs = GenerationJob.objects.all()[:8]
    saved_configs = SavedConfiguration.objects.all()[:6]
    completed_qs = GenerationJob.objects.filter(status="completed")
    total_generated_rows = completed_qs.aggregate(total=Sum("processed_rows"))["total"] or 0
    completed_count = completed_qs.count()
    active_count = GenerationJob.objects.filter(status__in=["queued", "running"]).count()

    context = {
        "recent_jobs": recent_jobs,
        "saved_configs": saved_configs,
        "templates_by_domain": list_templates_by_domain(),
        "total_generated_rows": total_generated_rows,
        "completed_count": completed_count,
        "active_count": active_count,
        "template_count": len(TEMPLATE_REGISTRY),
        "worker_status": get_worker_status(),
    }
    return render(request, "generator/dashboard.html", context)


def smart_generate(request: HttpRequest) -> HttpResponse:
    templates_by_domain = list_templates_by_domain()
    selected_template = request.GET.get("template") or "students"
    if selected_template not in TEMPLATE_REGISTRY:
        selected_template = "students"

    preview_schema: dict[str, Any] | None = None
    form_values = {
        "template_key": selected_template,
        "dataset_name": f"{TEMPLATE_REGISTRY[selected_template]['name'].split('&')[0].strip()} Dataset",
        "row_count": 1000,
        "column_count": min(12, len(TEMPLATE_REGISTRY[selected_template]["columns"])),
        "start_date": "",
        "end_date": "",
        "locale": "en_US",
        "output_format": "csv",
        "seed": request.GET.get("seed", "").strip(),
    }

    if request.method == "POST":
        action = request.POST.get("action", "preview")
        form_values = {
            "template_key": request.POST.get("template_key", selected_template),
            "dataset_name": request.POST.get("dataset_name", "").strip(),
            "row_count": request.POST.get("row_count", "1000"),
            "column_count": request.POST.get("column_count", "10"),
            "start_date": request.POST.get("start_date", "").strip(),
            "end_date": request.POST.get("end_date", "").strip(),
            "locale": request.POST.get("locale", "en_US"),
            "output_format": request.POST.get("output_format", "csv"),
            "seed": request.POST.get("seed", "").strip(),
        }
        try:
            if action == "generate_edited":
                raw_schema_json = request.POST.get("schema_json", "").strip()
                if not raw_schema_json:
                    raise SchemaValidationError("Schema payload is missing.")
                config = json.loads(raw_schema_json)
                if form_values["seed"]:
                    config["seed"] = form_values["seed"]
                job = _create_job_from_config(config, mode="smart")
                messages.success(request, f"Job '{job.dataset_name}' queued for generation.")
                return redirect("generator:job_detail", job_id=job.id)
            else:
                row_count = int(form_values["row_count"])
                column_count = int(form_values["column_count"])
                preview_schema = build_smart_schema(
                    template_key=form_values["template_key"],
                    dataset_name=form_values["dataset_name"] or "Smart Dataset",
                    row_count=row_count,
                    column_count=column_count,
                    start_date=form_values["start_date"] or None,
                    end_date=form_values["end_date"] or None,
                    locale=form_values["locale"],
                    output_format=form_values["output_format"],
                )
                if form_values["seed"]:
                    preview_schema["seed"] = int(form_values["seed"])
                validate_configuration(preview_schema)
                if action == "generate_direct":
                    job = _create_job_from_config(preview_schema, mode="smart")
                    messages.success(request, f"Job '{job.dataset_name}' queued for generation.")
                    return redirect("generator:job_detail", job_id=job.id)
        except (ValueError, json.JSONDecodeError, SchemaValidationError) as exc:
            messages.error(request, str(exc))

    context = {
        "templates_by_domain": templates_by_domain,
        "form_values": form_values,
        "preview_schema": preview_schema,
        "preview_schema_json": json.dumps(preview_schema) if preview_schema else "",
        "locales": SUPPORTED_LOCALES,
        "output_formats": SUPPORTED_OUTPUT_FORMATS,
        "column_types": SUPPORTED_COLUMN_TYPES,
        "max_rows": settings.DATAFORGE_MAX_ROWS_PER_JOB,
        "saved_seeds": SavedSeed.objects.all()[:50],
    }
    return render(request, "generator/smart_generate.html", context)


def custom_builder(request: HttpRequest) -> HttpResponse:
    initial_config: dict[str, Any] = {
        "dataset_name": "Custom Dataset",
        "output_format": "csv",
        "locale": "en_US",
        "seed": "",
        "tables": [
            {
                "name": "records",
                "row_count": 1000,
                "columns": [
                    {"name": "record_id", "type": "unique_id", "prefix": "REC-", "is_primary_key": True, "unique": True, "nullable": False, "distribution": "uniform"},
                    {"name": "full_name", "type": "text", "text_kind": "name", "nullable": False, "unique": False, "distribution": "uniform"},
                    {"name": "email", "type": "email", "nullable": False, "unique": False, "distribution": "uniform"},
                    {"name": "score", "type": "integer", "min_value": 1, "max_value": 100, "distribution": "normal", "nullable": False, "unique": False},
                ],
            }
        ],
        "quality": {
            "missing_pct": 0,
            "duplicate_pct": 0,
            "outlier_pct": 0,
            "inconsistent_case_pct": 0,
            "whitespace_pct": 0,
            "invalid_email_pct": 0,
            "target_columns": [],
        },
    }

    tpl_key = request.GET.get("template")
    if tpl_key and tpl_key in TEMPLATE_REGISTRY:
        tpl = TEMPLATE_REGISTRY[tpl_key]
        initial_config["dataset_name"] = tpl["name"]
        initial_config["tables"][0]["name"] = tpl_key
        initial_config["tables"][0]["columns"] = tpl["columns"]

    config_id = request.GET.get("config_id")
    if config_id:
        saved = get_object_or_404(SavedConfiguration, id=config_id)
        initial_config = saved.schema_json

    if request.method == "POST":
        action = request.POST.get("action", "generate")
        raw_payload = request.POST.get("payload_json", "").strip()
        try:
            config = json.loads(raw_payload)
            validated = validate_configuration(config)
            if action == "save_config":
                SavedConfiguration.objects.create(
                    name=validated["dataset_name"],
                    mode="manual",
                    schema_json=validated,
                    seed=validated.get("seed"),
                    locale=validated["locale"],
                    output_format=validated["output_format"],
                )
                messages.success(request, f"Saved configuration '{validated['dataset_name']}'.")
                initial_config = validated
            else:
                mode = "guided" if tpl_key else "manual"
                job = _create_job_from_config(validated, mode=mode)
                messages.success(request, f"Job '{job.dataset_name}' queued.")
                return redirect("generator:job_detail", job_id=job.id)
        except (json.JSONDecodeError, SchemaValidationError) as exc:
            messages.error(request, str(exc))
            try:
                initial_config = json.loads(raw_payload)
            except Exception:
                pass

    context = {
        "initial_config_json": json.dumps(initial_config),
        "templates_by_domain": list_templates_by_domain(),
        "locales": SUPPORTED_LOCALES,
        "output_formats": SUPPORTED_OUTPUT_FORMATS,
        "column_types": [t for t in SUPPORTED_COLUMN_TYPES if t != "foreign_key"],
        "distributions": SUPPORTED_DISTRIBUTIONS,
        "max_rows": settings.DATAFORGE_MAX_ROWS_PER_JOB,
        "saved_seeds": SavedSeed.objects.all()[:50],
        "prefill_seed": request.GET.get("seed", "").strip(),
    }
    return render(request, "generator/custom_builder.html", context)


def relational_project(request: HttpRequest) -> HttpResponse:
    preset_key = request.GET.get("preset") or "ecommerce_db"
    if preset_key not in RELATIONAL_PRESETS:
        preset_key = "ecommerce_db"

    preset = RELATIONAL_PRESETS[preset_key]
    initial_config: dict[str, Any] = {
        "dataset_name": preset["name"],
        "output_format": "sqlite",
        "locale": "en_US",
        "seed": "",
        "tables": preset["tables"],
        "quality": {
            "missing_pct": 0,
            "duplicate_pct": 0,
            "outlier_pct": 0,
            "broken_fk_pct": 0,
            "allow_corrupt_keys": False,
        },
    }

    config_id = request.GET.get("config_id")
    if config_id:
        saved = get_object_or_404(SavedConfiguration, id=config_id)
        initial_config = saved.schema_json

    if request.method == "POST":
        action = request.POST.get("action", "generate")
        raw_payload = request.POST.get("payload_json", "").strip()
        try:
            config = json.loads(raw_payload)
            validated = validate_configuration(config)
            if action == "save_config":
                SavedConfiguration.objects.create(
                    name=validated["dataset_name"],
                    mode="relational",
                    schema_json=validated,
                    seed=validated.get("seed"),
                    locale=validated["locale"],
                    output_format=validated["output_format"],
                )
                messages.success(request, f"Saved relational project '{validated['dataset_name']}'.")
                initial_config = validated
            else:
                job = _create_job_from_config(validated, mode="relational")
                messages.success(request, f"Relational job '{job.dataset_name}' queued.")
                return redirect("generator:job_detail", job_id=job.id)
        except (json.JSONDecodeError, SchemaValidationError) as exc:
            messages.error(request, str(exc))
            try:
                initial_config = json.loads(raw_payload)
            except Exception:
                pass

    context = {
        "presets": RELATIONAL_PRESETS,
        "selected_preset": preset_key,
        "initial_config_json": json.dumps(initial_config),
        "locales": SUPPORTED_LOCALES,
        "output_formats": SUPPORTED_OUTPUT_FORMATS,
        "column_types": SUPPORTED_COLUMN_TYPES,
        "distributions": SUPPORTED_DISTRIBUTIONS,
        "max_rows": settings.DATAFORGE_MAX_ROWS_PER_JOB,
        "saved_seeds": SavedSeed.objects.all()[:50],
        "prefill_seed": request.GET.get("seed", "").strip(),
    }
    return render(request, "generator/relational_project.html", context)


def extend_dataset(request: HttpRequest) -> HttpResponse:
    """Upload an existing CSV, inspect its columns & sample, and generate related tables."""
    upload_info: dict[str, Any] | None = request.session.get("extend_upload_info")
    max_mb = getattr(settings, "DATAFORGE_MAX_UPLOAD_MB", 25)

    if request.method == "POST":
        action = request.POST.get("action", "upload")
        if action == "upload":
            uploaded = request.FILES.get("csv_file")
            if not uploaded:
                messages.error(request, "Please select a CSV file to upload.")
            elif not uploaded.name.lower().endswith(".csv"):
                messages.error(request, "Only .csv files are supported in this version.")
            elif uploaded.size > max_mb * 1024 * 1024:
                messages.error(request, f"Uploaded CSV exceeds the {max_mb} MB limit.")
            else:
                dest_name = f"{uuid.uuid4()}_{Path(uploaded.name).name}"
                dest_path = settings.DATAFORGE_UPLOADS_DIR / dest_name
                with open(dest_path, "wb") as out:
                    for chunk in uploaded.chunks():
                        out.write(chunk)
                try:
                    with open(dest_path, "r", encoding="utf-8-sig", newline="") as f:
                        reader = csv.DictReader(f)
                        headers = list(reader.fieldnames or [])
                        if not headers:
                            raise ValueError("CSV file has no header row.")
                        sample_rows = []
                        row_count = 0
                        for row in reader:
                            row_count += 1
                            if len(sample_rows) < 5:
                                sample_rows.append(row)
                        if row_count == 0:
                            raise ValueError("CSV file contains no data rows.")

                    base_table = validate_identifier(
                        Path(uploaded.name).stem.lower().replace(" ", "_")[:40] or "uploaded_table",
                        kind="table",
                    )
                    clean_headers = [
                        validate_identifier(h.strip().replace(" ", "_"), kind="column")
                        if h.strip()
                        else f"col_{i+1}"
                        for i, h in enumerate(headers)
                    ]
                    upload_info = {
                        "original_name": uploaded.name,
                        "file_path": str(dest_path),
                        "table_name": base_table,
                        "headers": headers,
                        "clean_headers": clean_headers,
                        "row_count": row_count,
                        "sample_rows": sample_rows,
                    }
                    request.session["extend_upload_info"] = upload_info
                    messages.success(
                        request,
                        f"Loaded '{uploaded.name}' ({row_count:,} rows, {len(headers)} columns). "
                        "Select the ID column and configure related tables below.",
                    )
                except Exception as exc:
                    dest_path.unlink(missing_ok=True)
                    messages.error(request, f"Could not parse CSV: {exc}")

        elif action == "generate" and upload_info:
            try:
                id_col = request.POST.get("id_column", "").strip()
                if id_col not in upload_info["headers"]:
                    raise SchemaValidationError("Please select a valid ID column from the uploaded CSV.")
                child_table_name = validate_identifier(
                    request.POST.get("child_table_name", "related_records"),
                    kind="table",
                )
                child_rows = int(request.POST.get("child_row_count", 500))
                fk_col_name = validate_identifier(
                    request.POST.get("fk_column_name", id_col),
                    kind="column",
                )
                dataset_name = request.POST.get("dataset_name", "").strip() or f"Extended {upload_info['original_name']}"
                output_format = request.POST.get("output_format", "csv")

                parent_cols = [
                    {
                        "name": h,
                        "type": "text",
                        "is_primary_key": (h == id_col),
                        "unique": (h == id_col),
                        "nullable": False,
                        "distribution": "uniform",
                    }
                    for h in upload_info["headers"]
                ]
                child_cols = [
                    {
                        "name": "record_id",
                        "type": "unique_id",
                        "prefix": "EXT-",
                        "is_primary_key": True,
                        "unique": True,
                        "nullable": False,
                        "distribution": "uniform",
                    },
                    {
                        "name": fk_col_name,
                        "type": "foreign_key",
                        "ref_table": upload_info["table_name"],
                        "ref_column": id_col,
                        "nullable": False,
                        "unique": False,
                        "distribution": "uniform",
                    },
                    {
                        "name": "event_date",
                        "type": "date",
                        "start_date": "2024-01-01",
                        "end_date": "2026-11-26",
                        "nullable": False,
                        "unique": False,
                        "distribution": "uniform",
                    },
                    {
                        "name": "category",
                        "type": "categorical",
                        "categories": ["Standard", "Priority", "Follow-up", "Review"],
                        "nullable": False,
                        "unique": False,
                        "distribution": "uniform",
                    },
                    {
                        "name": "amount",
                        "type": "decimal",
                        "min_value": 10.0,
                        "max_value": 2500.0,
                        "decimal_places": 2,
                        "nullable": False,
                        "unique": False,
                        "distribution": "skewed",
                    },
                    {
                        "name": "notes",
                        "type": "text",
                        "text_kind": "sentence",
                        "nullable": False,
                        "unique": False,
                        "distribution": "uniform",
                    },
                ]
                extra_raw = request.POST.get("extra_columns_json", "").strip()
                if extra_raw:
                    extra_cols = json.loads(extra_raw)
                    if isinstance(extra_cols, list) and extra_cols:
                        child_cols = extra_cols

                raw_seed = request.POST.get("seed", "").strip()
                config = {
                    "dataset_name": dataset_name,
                    "output_format": output_format,
                    "locale": "en_US",
                    "seed": raw_seed or None,
                    "tables": [
                        {
                            "name": upload_info["table_name"],
                            "row_count": upload_info["row_count"],
                            "columns": parent_cols,
                            "is_external": True,
                            "source_file": upload_info["file_path"],
                            "id_column": id_col,
                        },
                        {
                            "name": child_table_name,
                            "row_count": child_rows,
                            "columns": child_cols,
                        },
                    ],
                }
                job = _create_job_from_config(
                    config,
                    mode="extend",
                    uploaded_file_path=upload_info["file_path"],
                )
                request.session.pop("extend_upload_info", None)
                messages.success(request, f"Extended dataset job '{job.dataset_name}' queued.")
                return redirect("generator:job_detail", job_id=job.id)
            except (ValueError, json.JSONDecodeError, SchemaValidationError) as exc:
                messages.error(request, str(exc))

    context = {
        "upload_info": upload_info,
        "max_upload_mb": max_mb,
        "output_formats": SUPPORTED_OUTPUT_FORMATS,
        "saved_seeds": SavedSeed.objects.all()[:50],
        "prefill_seed": request.GET.get("seed", "").strip(),
    }
    return render(request, "generator/extend_dataset.html", context)


@require_GET
def job_history(request: HttpRequest) -> HttpResponse:
    jobs = GenerationJob.objects.all()[:50]
    configs = SavedConfiguration.objects.all()[:30]
    return render(
        request,
        "generator/history.html",
        {"jobs": jobs, "saved_configs": configs},
    )


@require_GET
def job_detail(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    tables = job.configuration.get("tables", [])
    relationships = []
    for t in tables:
        for col in t.get("columns", []):
            if col.get("type") == "foreign_key":
                relationships.append(
                    f"{t['name']}.{col['name']} -> {col['ref_table']}.{col['ref_column']}"
                )

    preview_tables = (job.preview_json or {}).get("tables", {})
    export_notes = (job.preview_json or {}).get("export_notes", [])
    applied_counts = (job.quality_summary or {}).get("applied_counts", {})
    quality_items = [(k.replace("_", " ").title(), v) for k, v in applied_counts.items()]
    temporal_report = (job.quality_summary or {}).get("temporal_validation")
    existing_saved_seed = SavedSeed.objects.filter(seed_value=job.seed).first()
    context = {
        "job": job,
        "tables": tables,
        "relationships": relationships,
        "preview_tables": preview_tables,
        "export_notes": export_notes,
        "quality_items": quality_items,
        "temporal_report": temporal_report,
        "worker_status": get_worker_status(),
        "existing_saved_seed": existing_saved_seed,
    }
    return render(request, "generator/job_detail.html", context)


@require_GET
def job_status_api(request: HttpRequest, job_id: uuid.UUID) -> JsonResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    return JsonResponse(
        {
            "id": str(job.id),
            "status": job.status,
            "progress_percentage": job.progress_percentage,
            "processed_rows": job.processed_rows,
            "total_rows": job.total_rows,
            "error_message": job.error_message,
            "file_size": job.formatted_size,
            "is_terminal": job.is_terminal,
            "worker_status": get_worker_status(),
        }
    )


@require_GET
def worker_status_api(request: HttpRequest) -> JsonResponse:
    return JsonResponse(get_worker_status())


@require_POST
def job_cancel(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    if job.status == "queued":
        job.status = "cancelled"
        job.cancel_requested = True
        job.error_message = "Cancelled before worker started."
        job.save(update_fields=["status", "cancel_requested", "error_message"])
        messages.info(request, "Queued job cancelled.")
    elif job.status == "running":
        job.cancel_requested = True
        job.save(update_fields=["cancel_requested"])
        messages.info(request, "Cancellation requested. Worker will stop after the current batch.")
    return redirect("generator:job_detail", job_id=job.id)


@require_POST
def job_delete(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    if job.status in ("queued", "running"):
        if job.status == "queued":
            job.status = "cancelled"
            job.cancel_requested = True
            job.error_message = "Cancelled before deletion."
            job.save(update_fields=["status", "cancel_requested", "error_message"])
        else:
            job.cancel_requested = True
            job.save(update_fields=["cancel_requested"])
            messages.error(
                request,
                "Cannot delete an active running job. Cancellation has been requested; "
                "please wait until the job stops before deleting.",
            )
            return redirect("generator:job_detail", job_id=job.id)

    job_dir = settings.DATAFORGE_GENERATED_DIR / str(job.id)
    if job_dir.exists():
        shutil.rmtree(job_dir, ignore_errors=True)
    name = job.dataset_name
    job.delete()
    messages.success(request, f"Deleted job '{name}' and its generated files.")
    return redirect("generator:job_history")


@require_GET
def job_download(request: HttpRequest, job_id: uuid.UUID) -> FileResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    if job.status != "completed" or not job.file_path:
        raise Http404("Dataset output is not available.")
    path = _safe_media_path(job.file_path)
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name)


@require_GET
def job_dictionary_download(request: HttpRequest, job_id: uuid.UUID) -> FileResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    if job.status != "completed" or not job.data_dictionary_path:
        raise Http404("Data dictionary is not available.")
    path = _safe_media_path(job.data_dictionary_path)
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name)


@require_POST
def job_recreate(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    old_job = get_object_or_404(GenerationJob, id=job_id)
    use_same_seed = request.POST.get("seed_mode", "same") == "same"
    config = dict(old_job.configuration)
    config["seed"] = old_job.seed if use_same_seed else None
    try:
        new_job = _create_job_from_config(config, mode=old_job.mode, saved_config=old_job.saved_config)
        label = "same seed" if use_same_seed else "new random seed"
        messages.success(request, f"Re-queued '{new_job.dataset_name}' with {label}.")
        return redirect("generator:job_detail", job_id=new_job.id)
    except SchemaValidationError as exc:
        messages.error(request, str(exc))
        return redirect("generator:job_detail", job_id=old_job.id)


@require_GET
def load_saved_config(request: HttpRequest, config_id: uuid.UUID) -> HttpResponse:
    saved = get_object_or_404(SavedConfiguration, id=config_id)
    if saved.mode == "relational":
        return redirect(f"/relational/?config_id={saved.id}")
    return redirect(f"/builder/?config_id={saved.id}")


@require_POST
def delete_saved_config(request: HttpRequest, config_id: uuid.UUID) -> HttpResponse:
    saved = get_object_or_404(SavedConfiguration, id=config_id)
    saved.delete()
    messages.success(request, "Deleted saved configuration.")
    return redirect("generator:job_history")


@require_GET
def template_schema_api(request: HttpRequest, template_key: str) -> JsonResponse:
    if template_key not in TEMPLATE_REGISTRY:
        return JsonResponse({"error": "Template not found."}, status=404)
    return JsonResponse(TEMPLATE_REGISTRY[template_key])


@require_GET
def relational_preset_api(request: HttpRequest, preset_key: str) -> JsonResponse:
    if preset_key not in RELATIONAL_PRESETS:
        return JsonResponse({"error": "Preset not found."}, status=404)
    return JsonResponse(RELATIONAL_PRESETS[preset_key])


def _validate_seed_int(raw_val: Any) -> int:
    try:
        val = int(str(raw_val).strip())
    except (TypeError, ValueError):
        raise SchemaValidationError("Seed value must be a valid integer.")
    if val < -(2**63) or val > (2**63 - 1):
        raise SchemaValidationError("Seed value is out of 64-bit integer range.")
    return val


@require_GET
def seed_library(request: HttpRequest) -> HttpResponse:
    query = request.GET.get("q", "").strip()
    seeds = SavedSeed.objects.all()
    if query:
        seeds = seeds.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(source_dataset_name__icontains=query)
            | Q(seed_value__icontains=query)
        )
    return render(
        request,
        "generator/seed_library.html",
        {"seeds": seeds, "query": query},
    )


@require_POST
def seed_create(request: HttpRequest) -> HttpResponse:
    name = request.POST.get("name", "").strip()
    raw_seed = request.POST.get("seed_value", "").strip()
    description = request.POST.get("description", "").strip()

    if not name:
        messages.error(request, "Seed name is required.")
        return redirect("generator:seed_library")

    try:
        seed_val = _validate_seed_int(raw_seed)
    except SchemaValidationError as exc:
        messages.error(request, str(exc))
        return redirect("generator:seed_library")

    existing = SavedSeed.objects.filter(seed_value=seed_val).first()
    if existing:
        messages.info(
            request,
            f"Seed {seed_val} is already saved in your library as '{existing.name}'.",
        )
        return redirect("generator:seed_library")

    SavedSeed.objects.create(
        name=name[:200],
        seed_value=seed_val,
        description=description,
    )
    messages.success(request, f"Saved seed '{name}' ({seed_val}) to Seed Library.")
    return redirect("generator:seed_library")


@require_POST
def seed_edit(request: HttpRequest, seed_id: uuid.UUID) -> HttpResponse:
    seed_obj = get_object_or_404(SavedSeed, id=seed_id)
    name = request.POST.get("name", "").strip()
    raw_seed = request.POST.get("seed_value", "").strip()
    description = request.POST.get("description", "").strip()

    if not name:
        messages.error(request, "Seed name cannot be empty.")
        return redirect("generator:seed_library")

    try:
        seed_val = _validate_seed_int(raw_seed)
    except SchemaValidationError as exc:
        messages.error(request, str(exc))
        return redirect("generator:seed_library")

    conflict = SavedSeed.objects.filter(seed_value=seed_val).exclude(id=seed_obj.id).first()
    if conflict:
        messages.error(
            request,
            f"Another entry ('{conflict.name}') already uses seed value {seed_val}.",
        )
        return redirect("generator:seed_library")

    seed_obj.name = name[:200]
    seed_obj.seed_value = seed_val
    seed_obj.description = description
    seed_obj.save()
    messages.success(request, f"Updated seed '{seed_obj.name}'.")
    return redirect("generator:seed_library")


@require_POST
def seed_delete(request: HttpRequest, seed_id: uuid.UUID) -> HttpResponse:
    seed_obj = get_object_or_404(SavedSeed, id=seed_id)
    name = seed_obj.name
    seed_obj.delete()
    messages.success(request, f"Removed seed '{name}' from Seed Library.")
    return redirect("generator:seed_library")


@require_POST
def save_seed_from_job(request: HttpRequest, job_id: uuid.UUID) -> HttpResponse:
    job = get_object_or_404(GenerationJob, id=job_id)
    existing = SavedSeed.objects.filter(seed_value=job.seed).first()
    if existing:
        messages.info(
            request,
            f"Seed {job.seed} is already saved in your library as '{existing.name}'.",
        )
        return redirect("generator:job_detail", job_id=job.id)

    name = request.POST.get("name", "").strip() or job.dataset_name
    description = request.POST.get("description", "").strip()
    SavedSeed.objects.create(
        name=name[:200],
        seed_value=job.seed,
        description=description,
        source_dataset_name=job.dataset_name,
        source_job=job,
    )
    messages.success(request, f"Saved seed '{name}' ({job.seed}) to Seed Library.")
    return redirect("generator:job_detail", job_id=job.id)
