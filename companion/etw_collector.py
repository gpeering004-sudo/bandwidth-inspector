"""Lightweight Windows ETW (Microsoft-Windows-Kernel-Network) per-process collector.

Uses advapi32.dll StartTraceW / EnableTraceEx2 / OpenTraceW / ProcessTrace / ControlTraceW
to capture tiny ~48-byte network metadata events (PID, byte size, src/dst IP) with minimal
CPU and RAM overhead (<15 MB) — no packet payload copying.

Requires Windows Administrator privileges. When non-admin, degrades gracefully without
fabricating per-application bandwidth figures.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import ipaddress
import struct
import threading
import time
from collections import defaultdict
from typing import Any

import psutil

from agent.tools import is_critical_system_process

TRACE_SESSION_NAME = "BandwidthInspectorETW"
# Microsoft-Windows-Kernel-Network {7DD42A49-5329-4832-8DFD-43D979153A88}
KERNEL_NETWORK_GUID_BYTES = bytes.fromhex("492ad47d295332488dfd43d979153a88")

WNODE_FLAG_TRACED_GUID = 0x00020000
EVENT_TRACE_REAL_TIME_MODE = 0x00000100
EVENT_TRACE_CONTROL_STOP = 1
EVENT_CONTROL_CODE_ENABLE_PROVIDER = 1
PROCESS_TRACE_MODE_REAL_TIME = 0x00000100
PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000
INVALID_PROCESSTRACE_HANDLE = 0xFFFFFFFFFFFFFFFF

# Event IDs for Microsoft-Windows-Kernel-Network
IPV4_SEND_IDS = frozenset({10, 42})  # TcpIpSend, UdpIpSend
IPV4_RECV_IDS = frozenset({11, 43})  # TcpIpRecv, UdpIpRecv
IPV6_SEND_IDS = frozenset({26, 58})  # TcpIpSendIPV6, UdpIpSendIPV6
IPV6_RECV_IDS = frozenset({27, 59})  # TcpIpRecvIPV6, UdpIpRecvIPV6

APP_FRIENDLY_NAMES: dict[str, str] = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave Browser",
    "opera.exe": "Opera Browser",
    "python.exe": "Python",
    "pythonw.exe": "Python",
    "code.exe": "VS Code",
    "teams.exe": "Microsoft Teams",
    "ms-teams.exe": "Microsoft Teams",
    "zoom.exe": "Zoom",
    "onedrive.exe": "OneDrive",
    "svchost.exe": "Windows Service Host",
    "system": "Windows Kernel / System",
}


def friendly_app_name(proc_name: str) -> str:
    low = proc_name.strip().lower()
    if low in APP_FRIENDLY_NAMES:
        return APP_FRIENDLY_NAMES[low]
    if low.endswith(".exe"):
        return proc_name[:-4]
    return proc_name


def is_local_ip_bytes(raw_ip: bytes) -> bool:
    """Return True if raw IPv4 (4B) or IPv6 (16B) address is private, loopback, link-local, or multicast."""
    try:
        addr = ipaddress.ip_address(raw_ip)
        return bool(addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified)
    except ValueError:
        return False


def parse_kernel_network_userdata(event_id: int, user_data: bytes) -> dict[str, Any] | None:
    """Parse Microsoft-Windows-Kernel-Network UserData into pid, direction, size, and is_local."""
    if len(user_data) < 16:
        return None
    if event_id in IPV4_SEND_IDS or event_id in IPV4_RECV_IDS:
        pid, size = struct.unpack_from("<II", user_data, 0)
        daddr = user_data[8:12]
        saddr = user_data[12:16]
        direction = "upload" if event_id in IPV4_SEND_IDS else "download"
        remote_ip = daddr if direction == "upload" else saddr
        return {"pid": pid, "size": size, "direction": direction, "is_local": is_local_ip_bytes(remote_ip)}
    if event_id in IPV6_SEND_IDS or event_id in IPV6_RECV_IDS:
        if len(user_data) < 40:
            return None
        pid, size = struct.unpack_from("<II", user_data, 0)
        daddr = user_data[8:24]
        saddr = user_data[24:40]
        direction = "upload" if event_id in IPV6_SEND_IDS else "download"
        remote_ip = daddr if direction == "upload" else saddr
        return {"pid": pid, "size": size, "direction": direction, "is_local": is_local_ip_bytes(remote_ip)}
    return None


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _WNODE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wintypes.ULONG),
        ("ProviderId", wintypes.ULONG),
        ("HistoricalContext", ctypes.c_uint64),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", _GUID),
        ("ClientContext", wintypes.ULONG),
        ("Flags", wintypes.ULONG),
    ]


class _EVENT_TRACE_PROPERTIES(ctypes.Structure):
    _fields_ = [
        ("Wnode", _WNODE_HEADER),
        ("BufferSize", wintypes.ULONG),
        ("MinimumBuffers", wintypes.ULONG),
        ("MaximumBuffers", wintypes.ULONG),
        ("MaximumFileSize", wintypes.ULONG),
        ("LogFileMode", wintypes.ULONG),
        ("FlushTimer", wintypes.ULONG),
        ("EnableFlags", wintypes.ULONG),
        ("AgeLimit", wintypes.LONG),
        ("NumberOfBuffers", wintypes.ULONG),
        ("FreeBuffers", wintypes.ULONG),
        ("EventsLost", wintypes.ULONG),
        ("BuffersWritten", wintypes.ULONG),
        ("LogBuffersLost", wintypes.ULONG),
        ("RealTimeBuffersLost", wintypes.ULONG),
        ("LoggerThreadId", wintypes.HANDLE),
        ("LogFileNameOffset", wintypes.ULONG),
        ("LoggerNameOffset", wintypes.ULONG),
    ]


class _EVENT_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.USHORT),
        ("HeaderType", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("EventProperty", wintypes.USHORT),
        ("ThreadId", wintypes.ULONG),
        ("ProcessId", wintypes.ULONG),
        ("TimeStamp", ctypes.c_int64),
        ("ProviderId", _GUID),
        ("Id", wintypes.USHORT),
        ("Version", ctypes.c_ubyte),
        ("Channel", ctypes.c_ubyte),
        ("Level", ctypes.c_ubyte),
        ("Opcode", ctypes.c_ubyte),
        ("Task", wintypes.USHORT),
        ("Keyword", ctypes.c_uint64),
        ("TimeMatch", ctypes.c_uint64),
        ("ActivityId", _GUID),
    ]


class _EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("EventHeader", _EVENT_HEADER),
        ("BufferContext", ctypes.c_byte * 16),
        ("ExtendedDataCount", wintypes.USHORT),
        ("UserDataLength", wintypes.USHORT),
        ("ExtendedData", ctypes.c_void_p),
        ("UserData", ctypes.c_void_p),
        ("UserContext", ctypes.c_void_p),
    ]


class _EVENT_TRACE_LOGFILEW(ctypes.Structure):
    _fields_ = [
        ("LogFileName", wintypes.LPWSTR),
        ("LoggerName", wintypes.LPWSTR),
        ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", wintypes.ULONG),
        ("ProcessTraceMode", wintypes.ULONG),
        ("CurrentEvent", ctypes.c_byte * 88),
        ("LogfileHeader", ctypes.c_byte * 280),
        ("BufferCallback", ctypes.c_void_p),
        ("BufferSize", wintypes.ULONG),
        ("Filled", wintypes.ULONG),
        ("EventsLost", wintypes.ULONG),
        ("EventRecordCallback", ctypes.c_void_p),
        ("IsKernelTrace", wintypes.ULONG),
        ("Context", ctypes.c_void_p),
    ]


class EtwNetworkCollector:
    """Aggregates real-time ETW per-process network bytes by application."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._paused = False
        self._status = "stopped"
        self._last_error = ""
        self._trace_handle = ctypes.c_uint64(0)
        self._consumer_handle = INVALID_PROCESSTRACE_HANDLE
        self._thread: threading.Thread | None = None
        self._callback_ref: Any = None

        # pid -> { name, dl_bytes, ul_bytes, internet_bytes, local_bytes, last_dl, last_ul }
        self._pid_stats: dict[int, dict[str, Any]] = {}
        self._pid_names: dict[int, str] = {}
        self._last_snapshot_ts = time.time()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def status(self) -> str:
        return self._status

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = bool(paused)

    def reset(self) -> None:
        with self._lock:
            self._pid_stats.clear()
            self._last_snapshot_ts = time.time()

    def record_event(self, pid: int, direction: str, size: int, is_local: bool) -> None:
        """Record a parsed ETW network event (also usable directly in unit tests)."""
        if self._paused or size <= 0:
            return
        with self._lock:
            entry = self._pid_stats.get(pid)
            if entry is None:
                name = self._resolve_pid_name(pid)
                entry = {
                    "pid": pid,
                    "name": name,
                    "dl_bytes": 0,
                    "ul_bytes": 0,
                    "internet_bytes": 0,
                    "local_bytes": 0,
                    "prev_dl_bytes": 0,
                    "prev_ul_bytes": 0,
                }
                self._pid_stats[pid] = entry
            if direction == "download":
                entry["dl_bytes"] += size
            else:
                entry["ul_bytes"] += size
            if is_local:
                entry["local_bytes"] += size
            else:
                entry["internet_bytes"] += size

    def _resolve_pid_name(self, pid: int) -> str:
        if pid in self._pid_names:
            return self._pid_names[pid]
        if pid == 0:
            return "System Idle Process"
        if pid == 4:
            return "System"
        try:
            name = psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            name = f"pid_{pid}"
        self._pid_names[pid] = name
        return name

    def start(self) -> dict[str, Any]:
        """Start real-time ETW trace session (requires Windows Administrator privileges)."""
        if self._running:
            return {"status": "already_running"}

        try:
            if not bool(ctypes.windll.shell32.IsUserAnAdmin()):
                self._status = "requires_admin"
                self._last_error = "Administrator privileges required to start Windows Kernel-Network ETW session."
                return {"status": "requires_admin", "message": self._last_error}
        except Exception as exc:
            self._status = "error"
            self._last_error = str(exc)
            return {"status": "error", "message": self._last_error}

        advapi32 = ctypes.windll.advapi32
        name_bytes = (TRACE_SESSION_NAME + "\0").encode("utf-16-le")
        buf_size = ctypes.sizeof(_EVENT_TRACE_PROPERTIES) + len(name_bytes) + 64
        buf = ctypes.create_string_buffer(buf_size)
        props = _EVENT_TRACE_PROPERTIES.from_buffer(buf)
        props.Wnode.BufferSize = buf_size
        props.Wnode.Flags = WNODE_FLAG_TRACED_GUID
        props.Wnode.ClientContext = 1
        props.LogFileMode = EVENT_TRACE_REAL_TIME_MODE
        props.BufferSize = 64
        props.MinimumBuffers = 4
        props.MaximumBuffers = 16
        props.LoggerNameOffset = ctypes.sizeof(_EVENT_TRACE_PROPERTIES)

        # Stop any stale trace with the same name first
        advapi32.ControlTraceW(0, TRACE_SESSION_NAME, ctypes.byref(props), EVENT_TRACE_CONTROL_STOP)

        handle = ctypes.c_uint64(0)
        rc = advapi32.StartTraceW(ctypes.byref(handle), TRACE_SESSION_NAME, ctypes.byref(props))
        if rc != 0:
            self._status = "error"
            self._last_error = f"StartTraceW failed with Win32 error {rc}"
            return {"status": "error", "message": self._last_error}

        guid = _GUID.from_buffer_copy(KERNEL_NETWORK_GUID_BYTES)
        rc2 = advapi32.EnableTraceEx2(
            handle,
            ctypes.byref(guid),
            EVENT_CONTROL_CODE_ENABLE_PROVIDER,
            4,  # TRACE_LEVEL_INFORMATION
            0xFFFFFFFFFFFFFFFF,
            0,
            0,
            None,
        )
        if rc2 != 0:
            advapi32.ControlTraceW(handle, None, ctypes.byref(props), EVENT_TRACE_CONTROL_STOP)
            self._status = "error"
            self._last_error = f"EnableTraceEx2 failed with Win32 error {rc2}"
            return {"status": "error", "message": self._last_error}

        self._trace_handle = handle
        self._running = True
        self._status = "running"

        cb_type = ctypes.WINFUNCTYPE(None, ctypes.POINTER(_EVENT_RECORD))

        def _on_event(record_ptr: Any) -> None:
            rec = record_ptr.contents
            ev_id = rec.EventHeader.Id
            length = rec.UserDataLength
            if not rec.UserData or length < 16:
                return
            raw = ctypes.string_at(rec.UserData, length)
            parsed = parse_kernel_network_userdata(ev_id, raw)
            if parsed:
                pid = parsed["pid"] or rec.EventHeader.ProcessId
                self.record_event(pid, parsed["direction"], parsed["size"], parsed["is_local"])

        self._callback_ref = cb_type(_on_event)

        logfile = _EVENT_TRACE_LOGFILEW()
        logfile.LoggerName = TRACE_SESSION_NAME
        logfile.ProcessTraceMode = PROCESS_TRACE_MODE_REAL_TIME | PROCESS_TRACE_MODE_EVENT_RECORD
        logfile.EventRecordCallback = ctypes.cast(self._callback_ref, ctypes.c_void_p)

        advapi32.OpenTraceW.restype = ctypes.c_uint64
        c_handle = advapi32.OpenTraceW(ctypes.byref(logfile))
        if c_handle == INVALID_PROCESSTRACE_HANDLE:
            self.stop()
            self._status = "error"
            self._last_error = "OpenTraceW failed"
            return {"status": "error", "message": self._last_error}

        self._consumer_handle = c_handle
        self._thread = threading.Thread(
            target=lambda: advapi32.ProcessTrace(ctypes.byref(ctypes.c_uint64(c_handle)), 1, None, None),
            daemon=True,
        )
        self._thread.start()
        return {"status": "running"}

    def stop(self) -> None:
        self._running = False
        self._status = "stopped"
        try:
            advapi32 = ctypes.windll.advapi32
            if self._consumer_handle != INVALID_PROCESSTRACE_HANDLE:
                advapi32.CloseTrace(ctypes.c_uint64(self._consumer_handle))
                self._consumer_handle = INVALID_PROCESSTRACE_HANDLE
            if self._trace_handle.value:
                buf_size = ctypes.sizeof(_EVENT_TRACE_PROPERTIES) + 128
                buf = ctypes.create_string_buffer(buf_size)
                props = _EVENT_TRACE_PROPERTIES.from_buffer(buf)
                props.Wnode.BufferSize = buf_size
                props.LoggerNameOffset = ctypes.sizeof(_EVENT_TRACE_PROPERTIES)
                advapi32.ControlTraceW(self._trace_handle, None, ctypes.byref(props), EVENT_TRACE_CONTROL_STOP)
                self._trace_handle = ctypes.c_uint64(0)
        except Exception:
            pass

    def get_aggregated_apps(self) -> list[dict[str, Any]]:
        """Aggregate multi-process ETW byte counters by application name."""
        now = time.time()
        with self._lock:
            dt = max(now - self._last_snapshot_ts, 0.5)
            self._last_snapshot_ts = now

            apps: dict[str, dict[str, Any]] = defaultdict(
                lambda: {
                    "app_name": "",
                    "process_names": set(),
                    "pids": [],
                    "download_bytes": 0,
                    "upload_bytes": 0,
                    "internet_bytes": 0,
                    "local_bytes": 0,
                    "delta_dl_bytes": 0,
                    "delta_ul_bytes": 0,
                    "protected_system_process": False,
                }
            )

            for pid, st in self._pid_stats.items():
                app_label = friendly_app_name(st["name"])
                bucket = apps[app_label]
                bucket["app_name"] = app_label
                bucket["process_names"].add(st["name"])
                bucket["pids"].append(pid)
                bucket["download_bytes"] += st["dl_bytes"]
                bucket["upload_bytes"] += st["ul_bytes"]
                bucket["internet_bytes"] += st["internet_bytes"]
                bucket["local_bytes"] += st["local_bytes"]

                d_dl = max(0, st["dl_bytes"] - st["prev_dl_bytes"])
                d_ul = max(0, st["ul_bytes"] - st["prev_ul_bytes"])
                st["prev_dl_bytes"] = st["dl_bytes"]
                st["prev_ul_bytes"] = st["ul_bytes"]
                bucket["delta_dl_bytes"] += d_dl
                bucket["delta_ul_bytes"] += d_ul

                if is_critical_system_process(st["name"]):
                    bucket["protected_system_process"] = True

        result = []
        for b in apps.values():
            total_bytes = b["download_bytes"] + b["upload_bytes"]
            dl_kbps = round((b["delta_dl_bytes"] / 1024.0) / dt, 2)
            ul_kbps = round((b["delta_ul_bytes"] / 1024.0) / dt, 2)
            result.append({
                "app_name": b["app_name"],
                "process_count": len(b["pids"]),
                "process_names": sorted(b["process_names"]),
                "download_bytes": b["download_bytes"],
                "upload_bytes": b["upload_bytes"],
                "total_bytes": total_bytes,
                "download_mb": round(b["download_bytes"] / (1024 * 1024), 3),
                "upload_mb": round(b["upload_bytes"] / (1024 * 1024), 3),
                "total_mb": round(total_bytes / (1024 * 1024), 3),
                "internet_mb": round(b["internet_bytes"] / (1024 * 1024), 3),
                "local_mb": round(b["local_bytes"] / (1024 * 1024), 3),
                "download_kbps": dl_kbps,
                "upload_kbps": ul_kbps,
                "rate_kbps": round(dl_kbps + ul_kbps, 2),
                "protected_system_process": b["protected_system_process"],
                "data_classification": "Measured (Windows ETW)",
            })

        result.sort(key=lambda x: x["total_bytes"], reverse=True)
        return result[:25]
