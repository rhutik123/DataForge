# DataForge — Synthetic Data Generator

**Generate. Customize. Analyze.**

DataForge is a general-purpose synthetic dataset and relational database generator built with Python and Django. It is designed for learning and practising Microsoft Excel, Power BI, Python/Pandas, SQL, data cleaning, exploratory data analysis, statistics, and machine learning across any domain.

---

## Key Features

- **One-Click Windows Startup & Background Worker**: Double-click `start_dataforge.bat` — it runs migrations, starts the hidden background generation worker, launches the Django web server, and opens your browser automatically.
- **Light & Dark Mode**: Header theme toggle with OS preference detection and persistent `localStorage` state (no flash on reload).
- **Seed Library**: Save named random seeds in SQLite, search/edit/copy/delete seeds, save seeds directly from completed jobs, and select saved seeds on every generation page.
- **Three Generation Approaches**:
  - **Smart Generation**: Pick a domain template, specify exact row and column counts, preview and edit the suggested schema, and generate.
  - **Guided Custom Builder**: Load a domain template and add, remove, rename, reorder, and configure columns.
  - **Manual Schema Builder**: Build schemas completely from scratch with full control over types, ranges, distributions, nullability, and uniqueness.
- **Relational Dataset Projects**: Generate multi-table schemas with Primary Keys and Foreign Keys (`1-to-1`, `1-to-Many`, `Many-to-Many`) using O(1) compact ID descriptors or disk-backed SQLite FK lookups.
- **Extend Existing CSV**: Upload an existing CSV (up to 25 MB), inspect its columns and sample rows, confirm an ID column, and generate connected tables referencing those actual IDs.
- **Data Quality & Error Injection**: Inject missing values, business duplicate rows (preserving requested row counts and unique PKs), numeric outliers, inconsistent casing, unexpected whitespace, invalid emails, and optional broken foreign keys.
- **Multi-Million-Row Scalability**: Uses Python generators, batch processing, and streaming file writers so large datasets (1M+ to 10M rows) never load into RAM or browser memory.
- **Multiple Export Formats + Data Dictionary**: CSV (single file or multi-table ZIP), Excel XLSX (write-only mode with automatic worksheet splitting at 1,048,576 rows), incremental JSON, JSONL, SQLite (with `PRIMARY KEY`, `FOREIGN KEY`, `NOT NULL`, and `PRAGMA foreign_key_check`), plus a CSV Data Dictionary.

---

## Quick Start (Windows)

### First-Time Setup
Double-click **`setup_dataforge.bat`** (creates `.venv`, installs dependencies, compiles Tailwind CSS v4, creates `logs/` and `media/`, and runs database migrations).

### Normal Startup (Recommended — One Click)
Double-click **`start_dataforge.bat`**.
- Runs `launch_dataforge.py`
- Applies pending database migrations
- Starts the background generation worker silently (no second terminal window)
- Starts the Django web server (`http://127.0.0.1:8000/`)
- Opens DataForge in your default browser and supervises the worker

### Manual Development Usage
- **Web server only**: `.\.venv\Scripts\python.exe manage.py runserver`
  - Starts **only** the Django website (does **not** automatically start dataset processing). If you run `launch_dataforge.py` while `runserver` is already running, it detects the existing server, starts and supervises the missing worker, and will not terminate your external `runserver` on shutdown.
- **Combined Dev Mode (reloader + worker)**: Double-click **`dev_start.bat`** (or run `.\.venv\Scripts\python.exe launch_dataforge.py --dev`) to run Django's auto-reloader together with the supervised background worker.

### Closing DataForge
Double-click **`stop_dataforge.bat`** (or press `Ctrl+C` in the launcher window) to:
1. Signal graceful shutdown (`logs/shutdown.flag`)
2. Wait up to `DATAFORGE_SHUTDOWN_TIMEOUT` seconds (default `30`) for any active job to reach a safe batch boundary, close writers, clean partial files, and mark the job `cancelled`
3. Stop only the web server owned by the launcher (external `runserver` processes are left untouched)
4. Clean up verified PID and heartbeat files

---

## Seed Library & Reproducibility

- Visit **Seeds** in the navigation bar (`/seeds/`) to save, search, edit, copy, or delete named seeds.
- On any Job Detail page, click **Save Seed to Library** to store that run's seed with notes.
- Every generation page (**Smart Generate**, **Custom Builder**, **Relational**, **Extend CSV**) lets you auto-generate a fresh seed, type a seed manually, or pick a saved seed from the Seed Library.
- *Note*: Using the same seed with the exact same schema, configuration, and compatible DataForge generator version reproduces the same dataset.

---

## Supported Export Formats

| Format | Single Table | Multi-Table Relational | Notes |
| --- | --- | --- | --- |
| **CSV** | `.csv` | `.zip` of `.csv` files | Streamed in batches |
| **Excel (XLSX)** | `.xlsx` | Multi-sheet `.xlsx` | Write-only mode; auto-splits at 1,048,576 rows/sheet |
| **JSON** | `.json` array | `.json` object of named tables | Written incrementally |
| **JSONL** | `.jsonl` | `.zip` of `.jsonl` files | One JSON record per line |
| **SQLite** | `.sqlite3` | `.sqlite3` with PKs, FKs & NOT NULL | Verified with `PRAGMA foreign_key_check` |

---

## Worker Health & Troubleshooting

- The Dashboard displays the live **Generation Worker** status (`Online / Ready`, `Starting`, `Offline`, or `Error`).
- Worker logs are written to `logs/worker.log`.
- If the worker crashes unexpectedly, `launch_dataforge.py` restarts it safely (up to 3 times per minute), and any interrupted `running` jobs are automatically recovered on startup without staying stuck.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe manage.py test generator.tests -v 2
```

*(Tailwind CSS v4 build command: `.\.venv\Scripts\tailwindcss.exe -i .\generator\static\css\input.css -o .\generator\static\css\output.css --minify`)*

---

## Known Limitations (v1.1)

- **Extend Existing Dataset**: Supports `.csv` uploads up to 25 MB (`DATAFORGE_MAX_UPLOAD_MB`).
- **Single Worker**: `run_generation_worker` processes one queued job at a time to keep local CPU/RAM/disk usage predictable.
- **Parquet**: Not included in v1.1 to avoid heavy native dependencies.

---

## License

Licensed under the **MIT License** (see [LICENSE](LICENSE)).
