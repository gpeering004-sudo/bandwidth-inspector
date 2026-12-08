"""Windows system-wide & per-process network monitor for Bandwidth Inspector Companion.

Uses psutil for Measured session-level NIC download, upload, and total transferred bytes,
plus active socket mapping. Probes ETW (PktMon) and Npcap (wpcap.dll) availability;
never fabricates per-process byte counters or treats socket counts as bandwidth.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import psutil

from agent.tools import is_critical_system_process
from companion.etw_collector import EtwNetworkCollector


def _is_windows_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class SystemNetworkMonitor:
    """Lightweight Windows-optimized (8 GB RAM friendly) system network monitor."""

    def __init__(self) -> None:
        curr = psutil.net_io_counters()
        self._prev_counters = curr
        self._prev_ts = time.time()
        self._session_start_ts = self._prev_ts
        self._session_recv_bytes = 0
        self._session_sent_bytes = 0
        self._paused = False
        self._last_sample: dict[str, Any] | None = None
        self.etw = EtwNetworkCollector()
        self._capabilities = self._detect_capabilities()

    @staticmethod
    def _detect_capabilities() -> dict[str, Any]:
        pktmon_available = shutil.which("pktmon") is not None
        npcap_available = Path(r"C:\Windows\System32\wpcap.dll").exists() or Path(r"C:\Windows\System32\Npcap\wpcap.dll").exists()
        is_admin = _is_windows_admin()
        per_process_bytes_supported = is_admin
        backend_label = "psutil (Measured OS NIC)"
        if pktmon_available and npcap_available:
            backend_label = (
                "psutil (Measured OS NIC) + Windows ETW Ready"
                if is_admin
                else "psutil (Measured OS NIC) | PktMon ETW & Npcap detected (Admin required for per-app bytes)"
            )
        elif pktmon_available:
            backend_label = (
                "psutil (Measured OS NIC) + Windows ETW Ready"
                if is_admin
                else "psutil (Measured OS NIC) | PktMon ETW detected (Admin required for per-app bytes)"
            )
        elif npcap_available:
            backend_label = "psutil (Measured OS NIC) | Npcap detected (Admin required for per-app bytes)"
        return {
            "backend": backend_label,
            "etw_pktmon_available": pktmon_available,
            "npcap_available": npcap_available,
            "is_admin": is_admin,
            "per_process_bytes_supported": per_process_bytes_supported,
        }

    def set_paused(self, paused: bool) -> dict[str, Any]:
        self._paused = bool(paused)
        self.etw.set_paused(self._paused)
        if not self._paused:
            # Re-anchor delta baseline so traffic while paused is not counted on resume
            self._prev_counters = psutil.net_io_counters()
            self._prev_ts = time.time()
        return {"paused": self._paused}

    def reset_session(self) -> dict[str, Any]:
        self._prev_counters = psutil.net_io_counters()
        self._prev_ts = time.time()
        self._session_start_ts = self._prev_ts
        self._session_recv_bytes = 0
        self._session_sent_bytes = 0
        self._last_sample = None
        self.etw.reset()
        return {"reset": True, "session_start_ts": self._session_start_ts}

    def configure_etw(self, enable: bool, user_consent: bool = False) -> dict[str, Any]:
        if enable:
            if not user_consent:
                return {"status": "consent_required", "message": "Explicit user consent is required to enable ETW per-application monitoring."}
            res = self.etw.start()
            return res
        self.etw.stop()
        return {"status": "stopped"}

    def sample(self) -> dict[str, Any]:
        if self._paused and self._last_sample is not None:
            return {
                **self._last_sample,
                "paused": True,
                "system_nic": {
                    **self._last_sample["system_nic"],
                    "download_kbps": 0.0,
                    "upload_kbps": 0.0,
                    "total_rate_kbps": 0.0,
                },
            }

        now = time.time()
        curr = psutil.net_io_counters()
        dt = max(now - self._prev_ts, 0.5)

        sent_delta = max(0, curr.bytes_sent - self._prev_counters.bytes_sent)
        recv_delta = max(0, curr.bytes_recv - self._prev_counters.bytes_recv)
        self._prev_counters = curr
        self._prev_ts = now

        if not self._paused:
            self._session_sent_bytes += sent_delta
            self._session_recv_bytes += recv_delta

        upload_kbps = round((sent_delta / 1024.0) / dt, 2)
        download_kbps = round((recv_delta / 1024.0) / dt, 2)
        total_rate_kbps = round(download_kbps + upload_kbps, 2)
        session_total_bytes = self._session_recv_bytes + self._session_sent_bytes

        # Map active inet sockets to processes (socket count only; never treated as bandwidth)
        proc_map: dict[int, dict[str, Any]] = {}
        try:
            conns = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, OSError):
            conns = []

        conn_counts: dict[int, int] = defaultdict(int)
        established_counts: dict[int, int] = defaultdict(int)
        for c in conns:
            if c.pid:
                conn_counts[c.pid] += 1
                if c.status == "ESTABLISHED":
                    established_counts[c.pid] += 1

        for pid, total_conns in conn_counts.items():
            try:
                p = psutil.Process(pid)
                name = p.name()
                proc_map[pid] = {
                    "pid": pid,
                    "name": name,
                    "connections": total_conns,
                    "established": established_counts[pid],
                    "per_process_bandwidth": "Unavailable (Requires Admin ETW/Npcap)",
                    "protected_system_process": is_critical_system_process(name),
                    "data_classification": "Measured (Active Sockets) | Unavailable (Per-Process Bytes)",
                }
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        processes = sorted(
            proc_map.values(),
            key=lambda x: (x["established"], x["connections"]),
            reverse=True,
        )[:25]

        apps = self.etw.get_aggregated_apps() if self.etw.is_running else []

        result = {
            "timestamp": now,
            "session_start_ts": self._session_start_ts,
            "paused": self._paused,
            "backend": self._capabilities["backend"],
            "capabilities": self._capabilities,
            "etw_status": self.etw.status,
            "per_app_bytes_available": self.etw.is_running,
            "applications": apps,
            "system_nic": {
                "download_kbps": download_kbps,
                "upload_kbps": upload_kbps,
                "total_rate_kbps": total_rate_kbps,
                "session_recv_bytes": self._session_recv_bytes,
                "session_sent_bytes": self._session_sent_bytes,
                "session_total_bytes": session_total_bytes,
                "session_recv_mb": round(self._session_recv_bytes / (1024 * 1024), 3),
                "session_sent_mb": round(self._session_sent_bytes / (1024 * 1024), 3),
                "session_total_mb": round(session_total_bytes / (1024 * 1024), 3),
                "boot_recv_mb": round(curr.bytes_recv / (1024 * 1024), 2),
                "boot_sent_mb": round(curr.bytes_sent / (1024 * 1024), 2),
                "background_traffic": "Unavailable",
                "data_classification": "Measured",
            },
            "processes": processes,
        }
        self._last_sample = result
        return result
