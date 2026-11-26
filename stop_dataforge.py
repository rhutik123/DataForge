"""
Graceful shutdown script for DataForge.
Requests shutdown, waits up to DATAFORGE_SHUTDOWN_TIMEOUT seconds for the
worker to reach a safe batch boundary and exit cleanly, stops only the
launcher-owned web server, and cleans up verified PID/heartbeat files.
"""

import os
import signal
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOGS_DIR = BASE_DIR / "logs"
WORKER_PID_FILE = LOGS_DIR / "worker.pid"
SERVER_PID_FILE = LOGS_DIR / "server.pid"
HEARTBEAT_FILE = LOGS_DIR / "worker_heartbeat.json"
SHUTDOWN_FLAG_FILE = LOGS_DIR / "shutdown.flag"
DEFAULT_TIMEOUT = float(os.getenv("DATAFORGE_SHUTDOWN_TIMEOUT", "30"))


def _is_python_pid_alive(pid: int) -> bool:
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


def _read_pid(pid_file: Path) -> int | None:
    if not pid_file.exists():
        return None
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        return pid if pid > 0 else None
    except Exception:
        return None


def _terminate_pid(pid: int) -> None:
    if os.name == "nt":
        import subprocess
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def main() -> int:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    timeout = DEFAULT_TIMEOUT

    worker_pid = _read_pid(WORKER_PID_FILE)
    server_pid = _read_pid(SERVER_PID_FILE)

    print("Requesting graceful shutdown of DataForge...")
    SHUTDOWN_FLAG_FILE.write_text(str(time.time()), encoding="utf-8")

    # Wait for worker to finish active batch and exit cleanly
    if worker_pid and _is_python_pid_alive(worker_pid):
        print(f"Waiting up to {int(timeout)}s for worker (PID {worker_pid}) to exit gracefully...")
        deadline = time.time() + timeout
        while time.time() < deadline and _is_python_pid_alive(worker_pid):
            time.sleep(0.5)

        if _is_python_pid_alive(worker_pid):
            print(
                f"WARNING: Worker (PID {worker_pid}) did not exit gracefully within {int(timeout)}s. "
                "Forcing termination..."
            )
            _terminate_pid(worker_pid)
            time.sleep(0.5)
        else:
            print("Worker exited gracefully.")
    elif worker_pid:
        print("Stale worker PID file detected; cleaning up.")

    # Wait briefly for launcher-owned server to exit, then terminate only if owned & alive
    if server_pid and _is_python_pid_alive(server_pid):
        deadline = time.time() + 6.0
        while time.time() < deadline and _is_python_pid_alive(server_pid):
            time.sleep(0.4)
        if _is_python_pid_alive(server_pid):
            print(f"Stopping managed web server (PID {server_pid})...")
            _terminate_pid(server_pid)
            time.sleep(0.4)

    # Remove PID/heartbeat files only after verifying process exit
    if not (worker_pid and _is_python_pid_alive(worker_pid)):
        WORKER_PID_FILE.unlink(missing_ok=True)
        HEARTBEAT_FILE.unlink(missing_ok=True)
    else:
        print(f"ERROR: Worker PID {worker_pid} is still running.")
        return 1

    if not (server_pid and _is_python_pid_alive(server_pid)):
        SERVER_PID_FILE.unlink(missing_ok=True)
    else:
        print(f"ERROR: Server PID {server_pid} is still running.")
        return 1

    SHUTDOWN_FLAG_FILE.unlink(missing_ok=True)
    print("DataForge stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
