"""
Worker heartbeat, PID tracking, shutdown signaling, and interrupted-job recovery.
Uses standard library only (json, os, time, pathlib) so both the launcher
and Django web views can inspect worker health without heavy dependencies.
"""

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.utils import timezone

LOGS_DIR = Path(settings.BASE_DIR) / "logs"
HEARTBEAT_FILE = LOGS_DIR / "worker_heartbeat.json"
WORKER_PID_FILE = LOGS_DIR / "worker.pid"
SERVER_PID_FILE = LOGS_DIR / "server.pid"
SHUTDOWN_FLAG_FILE = LOGS_DIR / "shutdown.flag"
HEARTBEAT_STALE_SECONDS = 12.0


def ensure_logs_dir() -> Path:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    return LOGS_DIR


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                if exit_code.value != STILL_ACTIVE:
                    return False
                # Verify process image name contains python to avoid stale recycled PIDs
                buf = ctypes.create_unicode_buffer(512)
                size = ctypes.c_ulong(512)
                if ctypes.windll.kernel32.QueryFullProcessImageNameW(
                    handle, 0, buf, ctypes.byref(size)
                ):
                    exe_name = Path(buf.value).name.lower()
                    return "python" in exe_name
                return True
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def write_heartbeat(state: str = "ready", current_job_id: str | None = None, error: str = "") -> None:
    ensure_logs_dir()
    payload = {
        "pid": os.getpid(),
        "state": state,
        "current_job_id": current_job_id,
        "error": error,
        "timestamp": time.time(),
    }
    tmp = HEARTBEAT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(HEARTBEAT_FILE)


def clear_shutdown_flag() -> None:
    if SHUTDOWN_FLAG_FILE.exists():
        SHUTDOWN_FLAG_FILE.unlink(missing_ok=True)


def request_shutdown() -> None:
    ensure_logs_dir()
    SHUTDOWN_FLAG_FILE.write_text(str(time.time()), encoding="utf-8")


def is_shutdown_requested() -> bool:
    return SHUTDOWN_FLAG_FILE.exists()


def get_worker_status() -> dict[str, Any]:
    """
    Return a dict describing worker health:
      status: 'online' | 'starting' | 'offline' | 'error'
      label: 'Online / Ready' | 'Starting' | 'Offline' | 'Error'
      detail: human-readable explanation
    """
    if not HEARTBEAT_FILE.exists():
        if WORKER_PID_FILE.exists():
            try:
                pid = int(WORKER_PID_FILE.read_text(encoding="utf-8").strip())
                if is_pid_alive(pid):
                    return {
                        "status": "starting",
                        "label": "Starting",
                        "detail": "Background worker is initializing.",
                    }
            except Exception:
                pass
        return {
            "status": "offline",
            "label": "Offline",
            "detail": "Background worker is not running. Start DataForge using start_dataforge.bat.",
        }

    try:
        data = json.loads(HEARTBEAT_FILE.read_text(encoding="utf-8"))
        pid = int(data.get("pid", 0))
        ts = float(data.get("timestamp", 0))
        state = data.get("state", "ready")
        age = time.time() - ts

        if state == "error":
            return {
                "status": "error",
                "label": "Error",
                "detail": data.get("error") or "Worker reported an error. Check logs/worker.log.",
            }

        if age <= HEARTBEAT_STALE_SECONDS and (pid <= 0 or is_pid_alive(pid)):
            return {
                "status": "online",
                "label": "Online / Ready",
                "detail": "Background generation worker is active and ready.",
                "current_job_id": data.get("current_job_id"),
            }

        return {
            "status": "offline",
            "label": "Offline",
            "detail": "Worker heartbeat is stale. Queued jobs will resume once the worker restarts.",
        }
    except Exception:
        return {
            "status": "error",
            "label": "Error",
            "detail": "Could not read worker heartbeat status.",
        }


def recover_interrupted_jobs() -> dict[str, int]:
    """
    Recover any jobs left in 'running' state after an unexpected crash or shutdown.
    Cleans partial output and either marks cancelled, marks failed, or requeues safely.
    """
    from generator.models import GenerationJob

    stats = {"requeued": 0, "cancelled": 0, "failed": 0}
    stuck_jobs = GenerationJob.objects.filter(status="running")
    for job in stuck_jobs:
        job_dir = Path(settings.DATAFORGE_GENERATED_DIR) / str(job.id)
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)

        if job.cancel_requested or is_shutdown_requested():
            job.status = "cancelled"
            job.error_message = "Job was interrupted by shutdown and safely cancelled."
            job.completed_at = timezone.now()
            job.save(update_fields=["status", "error_message", "completed_at"])
            stats["cancelled"] += 1
        elif job.uploaded_file_path and not Path(job.uploaded_file_path).exists():
            job.status = "failed"
            job.error_message = (
                "Interrupted job could not be restarted because its uploaded source CSV is no longer present."
            )
            job.completed_at = timezone.now()
            job.save(update_fields=["status", "error_message", "completed_at"])
            stats["failed"] += 1
        else:
            job.status = "queued"
            job.processed_rows = 0
            job.progress_percentage = 0.0
            job.started_at = None
            job.error_message = ""
            job.save(
                update_fields=[
                    "status",
                    "processed_rows",
                    "progress_percentage",
                    "started_at",
                    "error_message",
                ]
            )
            stats["requeued"] += 1
    return stats
