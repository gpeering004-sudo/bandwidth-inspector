"""One-click Zero-Install Portable Launcher for Bandwidth Inspector.

Starts BandwidthInspectorService.exe (--run-foreground) and BandwidthInspectorDashboard.exe
in standard-user mode with a shared runtime directory, prevents duplicate instances,
opens http://localhost:8501 in the browser, and gracefully shuts down both child
processes on Exit / Ctrl+C.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import httpx

SERVICE_URL = "http://127.0.0.1:8765"
DASHBOARD_URL = "http://127.0.0.1:8501"


def _is_up(url: str) -> bool:
    try:
        r = httpx.get(url, timeout=1.0)
        return r.status_code == 200
    except Exception:
        return False


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent / "dist"


def _runtime_dir() -> Path:
    base = Path(os.getenv("LOCALAPPDATA", os.getenv("TEMP", "."))) / "BandwidthInspectorPortable"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _kill_tree(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        proc.terminate()


def main() -> int:
    base = _base_dir()
    svc_exe = base / "BandwidthInspectorService.exe"
    dash_exe = base / "BandwidthInspectorDashboard.exe"

    # Prevent duplicate instances: if both are already running, just open the browser
    if _is_up(f"{SERVICE_URL}/health") and _is_up(f"{DASHBOARD_URL}/_stcore/health"):
        print("Bandwidth Inspector is already running. Opening http://localhost:8501 ...")
        webbrowser.open("http://localhost:8501")
        return 0

    if not svc_exe.exists() or not dash_exe.exists():
        print(f"Missing executables in {base}. Expected BandwidthInspectorService.exe and BandwidthInspectorDashboard.exe.")
        return 1

    env = os.environ.copy()
    env["BI_RUNTIME_DIR"] = str(_runtime_dir())

    svc_proc: subprocess.Popen[bytes] | None = None
    dash_proc: subprocess.Popen[bytes] | None = None

    def _shutdown(*_args: object) -> None:
        print("\nShutting down Bandwidth Inspector gracefully...")
        _kill_tree(dash_proc)
        _kill_tree(svc_proc)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        if not _is_up(f"{SERVICE_URL}/health"):
            print("Starting Bandwidth Inspector Telemetry Companion (Standard User)...")
            svc_proc = subprocess.Popen(
                [str(svc_exe), "--run-foreground"],
                cwd=str(base),
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for _ in range(30):
                if _is_up(f"{SERVICE_URL}/health"):
                    break
                time.sleep(0.5)

        if not _is_up(f"{DASHBOARD_URL}/_stcore/health"):
            print("Starting Bandwidth Inspector Dashboard...")
            dash_proc = subprocess.Popen(
                [str(dash_exe)],
                cwd=str(base),
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for _ in range(45):
                if _is_up(f"{DASHBOARD_URL}/_stcore/health"):
                    break
                time.sleep(0.5)

        print("Bandwidth Inspector is ready at http://localhost:8501")
        webbrowser.open("http://localhost:8501")
        print("Keep this window open while monitoring. Press Enter or Ctrl+C to stop cleanly...")
        try:
            input()
        except EOFError:
            while True:
                time.sleep(1)
    finally:
        _shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
