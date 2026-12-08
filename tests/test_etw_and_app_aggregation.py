"""Tests for lightweight Windows ETW parsing, multi-PID app aggregation, and consent gates."""

from __future__ import annotations

import socket
import struct
from pathlib import Path

from fastapi.testclient import TestClient

from agent.memory import MemoryStore
from agent.orchestrator import BandwidthOrchestrator
from companion.etw_collector import EtwNetworkCollector, parse_kernel_network_userdata
from companion.server import app

client = TestClient(app)


def test_parse_ipv4_internet_vs_local() -> None:
    # TcpIpRecv (11): pid=1234, size=4096, daddr=192.168.1.50, saddr=8.8.8.8
    raw_internet = struct.pack(
        "<II4s4sHH",
        1234,
        4096,
        socket.inet_aton("192.168.1.50"),
        socket.inet_aton("8.8.8.8"),
        55000,
        443,
    )
    parsed = parse_kernel_network_userdata(11, raw_internet)
    assert parsed is not None
    assert parsed["pid"] == 1234
    assert parsed["direction"] == "download"
    assert parsed["size"] == 4096
    assert parsed["is_local"] is False

    # TcpIpSend (10) to 127.0.0.1 -> local
    raw_local = struct.pack(
        "<II4s4sHH",
        1234,
        1024,
        socket.inet_aton("127.0.0.1"),
        socket.inet_aton("127.0.0.1"),
        8765,
        55001,
    )
    parsed_local = parse_kernel_network_userdata(10, raw_local)
    assert parsed_local is not None
    assert parsed_local["direction"] == "upload"
    assert parsed_local["is_local"] is True


def test_multi_process_application_aggregation(tmp_path: Path) -> None:
    collector = EtwNetworkCollector()
    collector._pid_names[101] = "chrome.exe"
    collector._pid_names[102] = "chrome.exe"
    collector._pid_names[201] = "python.exe"

    collector.record_event(101, "download", 2_097_152, is_local=False)
    collector.record_event(102, "download", 1_048_576, is_local=False)
    collector.record_event(102, "upload", 524_288, is_local=True)
    collector.record_event(201, "download", 1024, is_local=True)

    apps = collector.get_aggregated_apps()
    chrome = next(a for a in apps if a["app_name"] == "Google Chrome")
    assert chrome["process_count"] == 2
    assert chrome["download_bytes"] == 3_145_728
    assert chrome["upload_bytes"] == 524_288
    assert chrome["internet_mb"] == 3.0
    assert chrome["local_mb"] == 0.5
    assert chrome["data_classification"] == "Measured (Windows ETW)"

    # Verify orchestrator + MCP integration on aggregated app record
    mem = MemoryStore(tmp_path / "etw_orch.db")
    orch = BandwidthOrchestrator(mem)
    res = orch.analyze_snapshot(
        [{
            "entity": chrome["app_name"],
            "entity_type": "application",
            "bytes_total": chrome["total_bytes"],
            "bytes_background": 0,
            "rate_kbps": 950.0,
            "data_classification": chrome["data_classification"],
        }],
        spike_threshold_kbps=512.0,
        auto_investigate=True,
        auto_mcp_persist=True,
        export_dir=tmp_path / "exports",
    )
    assert len(res["anomalies"]) == 1
    assert len(res["mcp_executions"]) == 2


def test_etw_endpoint_requires_consent() -> None:
    r = client.post("/api/system/etw", json={"enable": True, "user_consent": False})
    assert r.status_code == 200
    assert r.json()["status"] == "consent_required"
