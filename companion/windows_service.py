"""Windows Background Service for Bandwidth Inspector Telemetry.

Runs companion.telemetry_app:app on 127.0.0.1:8765 as a Windows Service
with safe port-conflict detection (never terminates any process).
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def check_port_available(port: int = 8765) -> tuple[bool, str]:
    """Check if port is free. Never terminates any process; reports conflicts safely."""
    my_pid = os.getpid()
    try:
        conns = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, OSError) as exc:
        return False, f"Cannot inspect sockets: {exc}"

    for c in conns:
        if c.status == "LISTEN" and c.laddr and c.laddr.port == port and c.pid and c.pid != my_pid:
            try:
                proc = psutil.Process(c.pid)
                return False, f"Port {port} is already in use by '{proc.name()}' (PID {c.pid}). Resolve conflict manually."
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return False, f"Port {port} is already in use by PID {c.pid}."
    return True, f"Port {port} is free"


def run_telemetry_server() -> None:
    import uvicorn
    from companion.telemetry_app import app

    ok, msg = check_port_available(8765)
    if not ok:
        raise RuntimeError(msg)
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")


if os.name == "nt":
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil

    class BandwidthInspectorService(win32serviceutil.ServiceFramework):
        _svc_name_ = "BandwidthInspectorService"
        _svc_display_name_ = "Bandwidth Inspector Telemetry Service"
        _svc_description_ = (
            "Lightweight privacy-first Windows network telemetry service "
            "(psutil NIC counters and consent-gated ETW per-application monitoring)."
        )

        def __init__(self, args: list[str]) -> None:
            super().__init__(args)
            self._stop_event = win32event.CreateEvent(None, 0, 0, None)
            self._server: object | None = None

        def SvcStop(self) -> None:
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self._stop_event)
            if self._server is not None and hasattr(self._server, "should_exit"):
                self._server.should_exit = True

        def SvcDoRun(self) -> None:
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED,
                (self._svc_name_, ""),
            )
            ok, msg = check_port_available(8765)
            if not ok:
                servicemanager.LogErrorMsg(f"{self._svc_name_}: {msg}")
                return

            import uvicorn
            from companion.telemetry_app import app

            config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="warning")
            server = uvicorn.Server(config)
            self._server = server

            t = threading.Thread(target=server.run, daemon=True)
            t.start()

            while t.is_alive():
                rc = win32event.WaitForSingleObject(self._stop_event, 1000)
                if rc == win32event.WAIT_OBJECT_0:
                    server.should_exit = True
                    break
                time.sleep(0.1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--run-foreground":
        run_telemetry_server()
    elif os.name == "nt":
        if len(sys.argv) == 1 and getattr(sys, "frozen", False):
            servicemanager.Initialize()
            servicemanager.PrepareToHostSingle(BandwidthInspectorService)
            servicemanager.StartServiceCtrlDispatcher()
        else:
            win32serviceutil.HandleCommandLine(BandwidthInspectorService)
