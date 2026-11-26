# DataForge — Synthetic Data Generator

**Generate. Customize. Analyze.**

DataForge is a general-purpose synthetic dataset and relational database generator built with Python and Django. It is designed for learning and practising Microsoft Excel, Power BI, Python/Pandas, SQL, data cleaning, exploratory data analysis, statistics, and machine learning across any domain.

---

## Key Features

- **Three Generation Approaches**:
  - **Smart Generation**: Pick a domain template, specify exact row and column counts, preview and edit the suggested schema, and generate.
  - **Guided Custom Builder**: Load a domain template and add, remove, rename, reorder, and configure columns.
  - **Manual Schema Builder**: Build schemas completely from scratch with full control over types, ranges, distributions, nullability, and uniqueness.
- **Diverse Domain Templates**: 12+ extensible templates covering Education, Business & Commerce, Technology, Science & Research, Agriculture, Healthcare, Transportation, and Surveys.
- **Relational Dataset Projects**: Generate multi-table schemas with Primary Keys and Foreign Keys (`1-to-1`, `1-to-Many`, `Many-to-Many` junction tables) while preserving referential integrity.
- **Extend Existing CSV**: Upload an existing CSV, inspect its columns and sample rows, confirm an ID column, and generate connected tables referencing those actual IDs.
- **Data Quality & Error Injection**: Independently configure missing values, duplicate rows, numeric outliers, inconsistent casing, unexpected whitespace, invalid emails, and optional broken foreign keys.
- **Multi-Million-Row Scalability**: Uses Python generators, batch processing, streaming file writers, and a separate Django management-command background worker (`run_generation_worker`) so large datasets (1M+ to 10M rows) never load into RAM or browser memory.
- **Multiple Export Formats + Data Dictionary**: CSV (single file or multi-table ZIP), Excel XLSX (write-only mode with automatic worksheet splitting at the 1,048,576-row limit), streaming JSON, JSONL, SQLite (with actual `PRIMARY KEY` and `FOREIGN KEY` constraints), plus a CSV Data Dictionary.
- **Reproducibility**: Automatic random seed per job with one-click **Recreate (Same Seed)** or **New Seed**.

---

## Technology Stack

- **Backend**: Python 3, Django, Django ORM, SQLite
- **Frontend**: Django Templates, HTML, Tailwind CSS (standalone CLI via `pytailwindcss`), Vanilla JavaScript
- **Generation & Export**: Python Standard Library (`random`, `csv`, `json`, `sqlite3`, `uuid`, `zipfile`), `Faker`, `OpenPyXL`

---

## Installation & Setup (Windows)

1. **Clone the repository and enter the project directory**:
   ```powershell
   cd dataforge
   ```

2. **Create and activate a virtual environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install Python dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure environment variables (optional)**:
   Copy `.env.example` to `.env` and adjust settings if needed:
   ```powershell
   copy .env.example .env
   ```

5. **Compile Tailwind CSS**:
   ```powershell
   .\.venv\Scripts\tailwindcss.exe -i .\generator\static\css\input.css -o .\generator\static\css\output.css --minify
   ```
   *(If you prefer Node/npm, `package.json` also provides `npm run build:css`.)*

6. **Run database migrations**:
   ```powershell
   python manage.py migrate
   ```

---

## Running DataForge on Windows

DataForge uses two processes: the Django web server and the background generation worker.

### Option A: One-click Windows launcher
Double-click `start_dataforge.bat` or run:
```powershell
.\start_dataforge.bat
```

### Option B: Start manually in two separate terminals
**Terminal 1 (Web Server):**
```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

**Terminal 2 (Generation Worker):**
```powershell
.\.venv\Scripts\python.exe manage.py run_generation_worker
```

Open `http://127.0.0.1:8000/` in your browser.

---

## Example Workflow

1. Open the **Dashboard** and click **Generate Dataset** (or **Create Related Dataset Project**).
2. Select **Students & Academic Records**, set **10,000** rows and **12** columns, and click **Preview Suggested Schema**.
3. Review or rename any column and click **Confirm Schema & Generate Dataset**.
4. Watch live progress on the Job Detail page, inspect the 100-row preview, and download the dataset or its Data Dictionary.

---

## Supported Export Formats

| Format | Single Table | Multi-Table Relational | Notes |
| --- | --- | --- | --- |
| **CSV** | `.csv` | `.zip` of `.csv` files | Streamed in batches |
| **Excel (XLSX)** | `.xlsx` | Multi-sheet `.xlsx` | Write-only mode; auto-splits at 1,048,576 rows/sheet |
| **JSON** | `.json` array | `.json` object of named tables | Written incrementally |
| **JSONL** | `.jsonl` | `.zip` of `.jsonl` files | One JSON record per line |
| **SQLite** | `.sqlite3` | `.sqlite3` with PKs & FKs | Uses transactions and `executemany` |

---

## Large Dataset Generation

- Jobs are queued in SQLite and processed one at a time by `python manage.py run_generation_worker`.
- Rows are generated in configurable batches (`DATAFORGE_DEFAULT_BATCH_SIZE`, default `25,000`, automatically scaled for wide tables) and streamed directly to disk.
- A safety limit (`DATAFORGE_MAX_ROWS_PER_JOB`, default `10,000,000`) prevents accidental resource exhaustion.
- Browser previews only store and render up to the first 100 rows per table.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe manage.py test generator.tests -v 2
```

---

## Known Limitations (v1.0)

- **Extend Existing Dataset**: Initial release supports `.csv` uploads up to 25 MB (`DATAFORGE_MAX_UPLOAD_MB`).
- **Single Worker**: `run_generation_worker` processes one large job at a time by design to keep local CPU/RAM/disk usage predictable.
- **Parquet**: Not included in v1.0 to avoid heavy native dependencies; CSV, XLSX, JSON, JSONL, and SQLite are supported out of the box.

---

## License

This project is licensed under the **MIT License** (see [LICENSE](LICENSE)) so learners, educators, and developers can freely use, modify, and distribute DataForge.
