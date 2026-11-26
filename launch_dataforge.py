"""
DataForge One-Click Launcher & Worker Supervisor.

Handles:
- Checking virtual environment & dependencies
- Applying pending migrations
- Independently detecting an already-running web server vs. background worker
- Starting & supervising the hidden background worker (even if Django was
  started separately via `python manage.py runserver`)
- Never starting a duplicate Django server on port 8000
- Never terminating an external web server it does not own
- Graceful shutdown with configurable timeout
"""

import argparse
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOGS_DIR = BASE_DIR / "logs"
WORKER_LOG = LOGS_DIR / "worker.log"
WORKER_PID_FILE = LOGS_DIR / "worker.pid"
SERVER_PID_FILE = LOGS_DIR / "server.pid"
HEARTBEAT_FILE = LOGS_DIR / "worker_heartbeat.json"
SHUTDOWN_FLAG_FILE = LOGS_DIR / "shutdown.flag"
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8000
APP_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/"
HEARTBEAT_STALE_SECONDS = 12.0
DEFAULT_SHUTDOWN_TIMEOUT = float(os.getenv("DATAFORGE_SHUTDOWN_TIMEOUT", "30"))


def _find_python() -> Path:
    if os.name == "nt":
        venv_py = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = BASE_DIR / ".venv" / "bin" / "python"
    if venv_py.exists():
        return venv_py
    return Path(sys.executable)


def _check_dependencies(python_exe: Path) -> bool:
    if Path(sys.executable).resolve() == python_exe.resolve():
        required = ("django", "faker", "openpyxl", "dotenv")
        return all(importlib.util.find_spec(pkg) is not None for pkg in required)
    res = subprocess.run(
        [str(python_exe), "-c", "import django, faker, openpyxl, dotenv"],
        cwd=str(BASE_DIR),
        capture_output=True,
    )
    return res.returncode == 0


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                if code.value != 259:
                    return False
                buf = ctypes.create_unicode_buffer(512)
                size = ctypes.c_ulong(512)
                if ctypes.windll.kernel32.QueryFullProcessImageNameW(
                    handle, 0, buf, ctypes.byref(size)
                ):
                    return "python" in Path(buf.value).name.lower()
                return True
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_live_pid(pid_file: Path) -> int | None:
    if not pid_file.exists():
        return None
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except Exception:
        pid_file.unlink(missing_ok=True)
        return None
    if _is_pid_alive(pid):
        return pid
    # Clean up stale PID file
    pid_file.unlink(missing_ok=True)
    return None


def _is_server_responding(url: str = APP_URL) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status < 500
    except Exception:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.8)
            return sock.connect_ex((SERVER_HOST, SERVER_PORT)) == 0


def _is_worker_healthy() -> bool:
    pid = _read_live_pid(WORKER_PID_FILE)
    if pid is None:
        return False
    if not HEARTBEAT_FILE.exists():
        return True  # freshly starting
    try:
        data = json.loads(HEARTBEAT_FILE.read_text(encoding="utf-8"))
        ts = float(data.get("timestamp", 0))
        state = data.get("state", "ready")
        if state == "error":
            return False
        return (time.time() - ts) <= HEARTBEAT_STALE_SECONDS
    except Exception:
        return False


def _write_worker_error_heartbeat(msg: str) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": 0,
        "state": "error",
        "current_job_id": None,
        "error": msg,
        "timestamp": time.time(),
    }
    HEARTBEAT_FILE.write_text(json.dumps(payload), encoding="utf-8")


def _start_worker(python_exe: Path) -> subprocess.Popen:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_fp = open(WORKER_LOG, "a", encoding="utf-8")
    kwargs: dict = {
        "cwd": str(BASE_DIR),
        "stdout": log_fp,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    proc = subprocess.Popen(
        [str(python_exe), "manage.py", "run_generation_worker"],
        **kwargs,
    )
    proc._log_fp = log_fp
    return proc


def _wait_for_server(url: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_server_responding(url):
            return True
        time.sleep(0.4)
    return False


def _recover_jobs_via_manage(python_exe: Path) -> None:
    subprocess.run(
        [
            str(python_exe),
            "manage.py",
            "shell",
            "-c",
            "from generator.services.worker_health import recover_interrupted_jobs; recover_interrupted_jobs()",
        ],
        cwd=str(BASE_DIR),
        capture_output=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="DataForge Launcher & Worker Supervisor")
    parser.add_argument(
        "--dev",
        action="store_true",
        help="Run Django runserver WITH auto-reloader for development while supervising the worker.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the web browser automatically.",
    )
    args = parser.parse_args()

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    python_exe = _find_python()

    print("=========================================")
    print("  DataForge — Synthetic Data Generator")
    print("=========================================")
    print(f"Using Python: {python_exe}")

    if not _check_dependencies(python_exe):
        print("ERROR: Required dependencies are missing. Please run setup_dataforge.bat first.")
        return 1

    server_running = _is_server_responding(APP_URL)
    worker_healthy = _is_worker_healthy()

    if server_running and worker_healthy:
        print(f"DataForge (web server and worker) is already running at {APP_URL}")
        if not args.no_browser:
            webbrowser.open(APP_URL)
        return 0

    if SHUTDOWN_FLAG_FILE.exists():
        SHUTDOWN_FLAG_FILE.unlink(missing_ok=True)

    print("Applying database migrations...")
    mig = subprocess.run(
        [str(python_exe), "manage.py", "migrate", "--noinput"],
        cwd=str(BASE_DIR),
    )
    if mig.returncode != 0:
        print("ERROR: Database migration failed.")
        return 1

    # Start or attach to worker
    worker_proc: subprocess.Popen | None = None
    external_worker_pid = _read_live_pid(WORKER_PID_FILE)
    if external_worker_pid:
        print(f"Monitoring existing background worker (PID {external_worker_pid}).")
    else:
        print("Starting background generation worker (hidden)...")
        worker_proc = _start_worker(python_exe)

    # Start web server only if not already running
    server_proc: subprocess.Popen | None = None
    server_owned = False
    if server_running:
        print(
            f"Detected an already-running web server at {APP_URL}. "
            "Supervising background worker only (will not terminate external web server)."
        )
    else:
        cmd = [str(python_exe), "manage.py", "runserver", f"{SERVER_HOST}:{SERVER_PORT}"]
        if not args.dev:
            cmd.append("--noreload")
        print(f"Starting Django web server on {APP_URL} {'(dev reloader)' if args.dev else ''}...")
        server_proc = subprocess.Popen(cmd, cwd=str(BASE_DIR))
        server_owned = True
        SERVER_PID_FILE.write_text(str(server_proc.pid), encoding="utf-8")

        if _wait_for_server(APP_URL):
            print(f"DataForge is ready! Opening {APP_URL}")
            if not args.no_browser:
                webbrowser.open(APP_URL)
        else:
            print(f"Server started; open {APP_URL} in your browser.")

    if server_running and not args.no_browser:
        webbrowser.open(APP_URL)

    print("Keep this window open while using DataForge, or run stop_dataforge.bat to shut down.")

    restart_timestamps: list[float] = []
    worker_disabled = False
    try:
        while True:
            if SHUTDOWN_FLAG_FILE.exists():
                print("Shutdown requested via stop_dataforge.bat...")
                break

            if server_owned and server_proc is not None and server_proc.poll() is not None:
                print(f"Managed web server exited with code {server_proc.returncode}.")
                break

            if not server_owned and not _is_server_responding(APP_URL):
                print("External web server stopped responding. Stopping worker supervision...")
                break

            # Supervise worker (whether launched by us or attached externally)
            worker_exited = False
            exit_code = None
            if worker_proc is not None:
                if worker_proc.poll() is not None:
                    worker_exited = True
                    exit_code = worker_proc.returncode
                    try:
                        worker_proc._log_fp.close()
                    except Exception:
                        pass
                    worker_proc = None
            elif not worker_disabled:
                # Attached external worker: check PID + heartbeat
                if _read_live_pid(WORKER_PID_FILE) is None:
                    worker_exited = True

            if worker_exited and not SHUTDOWN_FLAG_FILE.exists() and not worker_disabled:
                print(
                    f"WARNING: Background worker exited unexpectedly"
                    f"{f' (code {exit_code})' if exit_code is not None else ''}. "
                    "Recovering interrupted jobs..."
                )
                _recover_jobs_via_manage(python_exe)
                now = time.time()
                restart_timestamps = [t for t in restart_timestamps if now - t < 60.0]
                if len(restart_timestamps) >= 3:
                    err_msg = (
                        "Background worker exited repeatedly. Check logs/worker.log. "
                        "Automatic restart paused."
                    )
                    print(f"ERROR: {err_msg}")
                    _write_worker_error_heartbeat(err_msg)
                    worker_disabled = True
                else:
                    restart_timestamps.append(now)
                    worker_proc = _start_worker(python_exe)

            time.sleep(1.5)

    except KeyboardInterrupt:
        print("\nShutting down DataForge...")

    finally:
        SHUTDOWN_FLAG_FILE.write_text(str(time.time()), encoding="utf-8")

        # Wait for worker to finish active batch and exit cleanly
        deadline = time.time() + DEFAULT_SHUTDOWN_TIMEOUT
        if worker_proc is not None and worker_proc.poll() is None:
            print(f"Waiting up to {int(DEFAULT_SHUTDOWN_TIMEOUT)}s for worker to finish safe batch shutdown...")
            while time.time() < deadline and worker_proc.poll() is None:
                time.sleep(0.5)
            if worker_proc.poll() is None:
                print("WARNING: Worker did not exit within timeout; terminating worker.")
                worker_proc.terminate()
                try:
                    worker_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    worker_proc.kill()
            try:
                worker_proc._log_fp.close()
            except Exception:
                pass

        # Stop only the web server owned by this launcher
        if server_owned and server_proc is not None:
            if server_proc.poll() is None:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
            if _read_live_pid(SERVER_PID_FILE) is None:
                SERVER_PID_FILE.unlink(missing_ok=True)

        if _read_live_pid(WORKER_PID_FILE) is None:
            WORKER_PID_FILE.unlink(missing_ok=True)
            HEARTBEAT_FILE.unlink(missing_ok=True)

        SHUTDOWN_FLAG_FILE.unlink(missing_ok=True)
        print("DataForge stopped cleanly.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
