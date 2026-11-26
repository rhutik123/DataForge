"""
DataForge One-Click Windows/Cross-Platform Launcher.
Starts the hidden background generation worker, runs migrations,
launches the Django web server (--noreload), opens the browser,
and supervises the worker process.
"""

import importlib.util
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
SHUTDOWN_FLAG_FILE = LOGS_DIR / "shutdown.flag"
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8000
APP_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/"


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


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.8)
        return sock.connect_ex((host, port)) == 0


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
                return code.value == 259
            return False
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_pid(pid_file: Path) -> int | None:
    if not pid_file.exists():
        return None
    try:
        return int(pid_file.read_text(encoding="utf-8").strip())
    except Exception:
        return None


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
    proc._log_fp = log_fp  # keep reference until closed
    return proc


def _wait_for_server(url: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status < 500:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def main() -> int:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    python_exe = _find_python()

    print("=========================================")
    print("  DataForge — Synthetic Data Generator")
    print("=========================================")
    print(f"Using Python: {python_exe}")

    if not _check_dependencies(python_exe):
        print("ERROR: Required dependencies are missing. Please run setup_dataforge.bat first.")
        return 1

    # Detect already-running instance
    existing_server = _read_pid(SERVER_PID_FILE)
    if _is_port_open(SERVER_HOST, SERVER_PORT) or (existing_server and _is_pid_alive(existing_server)):
        print(f"DataForge is already running at {APP_URL}")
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

    # Start worker only if not already alive
    existing_worker = _read_pid(WORKER_PID_FILE)
    worker_proc: subprocess.Popen | None = None
    if existing_worker and _is_pid_alive(existing_worker):
        print(f"Background worker already running (PID {existing_worker}).")
    else:
        print("Starting background generation worker (hidden)...")
        worker_proc = _start_worker(python_exe)

    print(f"Starting Django web server on {APP_URL} ...")
    server_proc = subprocess.Popen(
        [str(python_exe), "manage.py", "runserver", f"{SERVER_HOST}:{SERVER_PORT}", "--noreload"],
        cwd=str(BASE_DIR),
    )
    SERVER_PID_FILE.write_text(str(server_proc.pid), encoding="utf-8")

    if _wait_for_server(APP_URL):
        print(f"DataForge is ready! Opening {APP_URL}")
        webbrowser.open(APP_URL)
    else:
        print(f"Server started; open {APP_URL} in your browser.")

    print("Keep this window open while using DataForge, or run stop_dataforge.bat to shut down.")

    restart_timestamps: list[float] = []
    try:
        while True:
            if SHUTDOWN_FLAG_FILE.exists():
                print("Shutdown requested via stop_dataforge.bat...")
                break

            if server_proc.poll() is not None:
                print(f"Web server exited with code {server_proc.returncode}.")
                break

            if worker_proc is not None and worker_proc.poll() is not None:
                exit_code = worker_proc.returncode
                try:
                    worker_proc._log_fp.close()
                except Exception:
                    pass

                if SHUTDOWN_FLAG_FILE.exists():
                    break

                now = time.time()
                restart_timestamps = [t for t in restart_timestamps if now - t < 60.0]
                if len(restart_timestamps) >= 3:
                    print(
                        "ERROR: Background worker exited repeatedly (code "
                        f"{exit_code}). Check logs/worker.log. Not restarting again."
                    )
                    worker_proc = None
                else:
                    print(
                        f"WARNING: Background worker exited unexpectedly (code {exit_code}). "
                        "Restarting safely..."
                    )
                    restart_timestamps.append(now)
                    worker_proc = _start_worker(python_exe)

            time.sleep(1.5)

    except KeyboardInterrupt:
        print("\nShutting down DataForge...")

    finally:
        SHUTDOWN_FLAG_FILE.write_text(str(time.time()), encoding="utf-8")
        if server_proc.poll() is None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()

        if worker_proc is not None and worker_proc.poll() is None:
            try:
                worker_proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                worker_proc.terminate()
            try:
                worker_proc._log_fp.close()
            except Exception:
                pass

        SERVER_PID_FILE.unlink(missing_ok=True)
        SHUTDOWN_FLAG_FILE.unlink(missing_ok=True)
        print("DataForge stopped cleanly.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
