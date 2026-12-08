"""Tests for Agentic AI Memory, Tools, Orchestration, LLM Fallback, and Real MCP."""

from __future__ import annotations

from pathlib import Path

from agent.llm import explain_with_agent
from agent.memory import MemoryStore
from agent.orchestrator import BandwidthOrchestrator
from agent.tools import (
    calculate_bandwidth_metrics,
    dns_ip_lookup,
    generate_usage_report,
    is_critical_system_process,
)
from mcp_servers.client import call_mcp_tool


def test_memory_trust_and_retention(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    mem = MemoryStore(db)
    mem.trust_entity("youtube.com", "website")
    assert mem.is_trusted("youtube.com") is True
    mem.untrust_entity("youtube.com")
    assert mem.is_trusted("youtube.com") is False

    mem.record_usage("test", "example.com", "website", 1024 * 1024, 512 * 1024, 120.0, "Estimated")
    assert len(mem.get_recent_usage()) == 1
    mem.delete_all_history()
    assert len(mem.get_recent_usage()) == 0


def test_orchestrator_spike_and_dedup(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "orch.db")
    orch = BandwidthOrchestrator(mem)
    items = [
        {"entity": "stream.example.com", "bytes_total": 5 * 1024 * 1024, "bytes_background": 3 * 1024 * 1024, "rate_kbps": 900.0},
    ]
    res1 = orch.analyze_snapshot(items, spike_threshold_kbps=512.0, cooldown_sec=120)
    assert len(res1["anomalies"]) >= 1

    # Second immediate call should be deduplicated
    res2 = orch.analyze_snapshot(items, spike_threshold_kbps=512.0, cooldown_sec=120)
    assert len(res2["anomalies"]) == 0


def test_tools_consent_and_system_protection(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "tools.db")
    blocked = dns_ip_lookup("example.com", user_consent=False, memory=mem)
    assert blocked["status"] == "consent_required"

    assert is_critical_system_process("svchost.exe") is True
    assert is_critical_system_process("lsass.exe") is True
    assert is_critical_system_process("chrome.exe") is False

    metrics = calculate_bandwidth_metrics(2 * 1024 * 1024, 10.0, 1024 * 1024)
    assert metrics["background_pct"] == 50.0

    csv_text = generate_usage_report([{"entity": "a.com", "bytes_total": 1048576, "rate_kbps": 50}], memory=mem)
    assert "a.com" in csv_text


def test_llm_offline_fallback(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "llm.db")
    res = explain_with_agent("youtube.com", {"bytes_total": 20_000_000, "rate_kbps": 800}, mem, use_groq=False)
    assert res["mode"] == "offline_rule_based"
    assert "youtube.com" in res["explanation"]


def test_real_mcp_filesystem_and_sqlite(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("BI_EXPORT_DIR", str(tmp_path / "exports"))
    mem = MemoryStore(tmp_path / "mcp.db")

    save_res = call_mcp_tool(
        "filesystem",
        "save_report_file",
        {"filename": "test_report.csv", "content": "domain,mb\nexample.com,1.5\n"},
        memory=mem,
    )
    assert "saved" in str(save_res["result"])

    list_res = call_mcp_tool("filesystem", "list_exported_reports", {}, memory=mem)
    assert "test_report.csv" in str(list_res["result"])

    sql_res = call_mcp_tool("sqlite", "list_trusted_entities", {}, memory=mem)
    assert sql_res["server"] == "sqlite"


def test_autonomous_anomaly_investigation_with_mcp(tmp_path: Path) -> None:
    db = tmp_path / "auto.db"
    export_dir = tmp_path / "auto_exports"
    mem = MemoryStore(db)
    mem.trust_entity("trusted.example.com", "website")
    orch = BandwidthOrchestrator(mem)

    items = [
        {"entity": "trusted.example.com", "bytes_total": 50_000_000, "bytes_background": 0, "rate_kbps": 2000.0},
        {"entity": "heavy-video.example.com", "bytes_total": 20_000_000, "bytes_background": 12_000_000, "rate_kbps": 1100.0},
    ]
    res = orch.analyze_snapshot(
        items,
        spike_threshold_kbps=512.0,
        auto_investigate=True,
        use_groq=False,
        auto_mcp_persist=True,
        export_dir=export_dir,
    )
    assert len(res["anomalies"]) >= 1
    assert len(res["investigations"]) == 1
    assert res["investigations"][0]["mode"] == "offline_rule_based"
    assert len(res["mcp_executions"]) == 2
    assert (export_dir / "anomaly_heavy_video_example_com.md").exists()

    logs = mem.get_activity_log(limit=30)
    categories = {row["category"] for row in logs}
    assert {"memory", "orchestration", "llm", "mcp"}.issubset(categories)


def test_groq_mcp_tool_registry_and_consent_gate(tmp_path: Path) -> None:
    from agent.llm import _build_groq_tools, _dispatch_tool_call

    tool_names = {t["function"]["name"] for t in _build_groq_tools()}
    assert {
        "mcp_sqlite_query_usage_history",
        "mcp_sqlite_list_trusted_entities",
        "mcp_sqlite_get_recent_alerts",
        "mcp_filesystem_save_report_file",
        "mcp_filesystem_list_exported_reports",
        "mcp_fetch_url_headers",
        "dns_ip_lookup",
    }.issubset(tool_names)

    mem = MemoryStore(tmp_path / "dispatch.db")
    blocked = _dispatch_tool_call("mcp_fetch_url_headers", {"url": "https://example.com"}, "example.com", False, mem)
    assert "consent_required" in str(blocked["result"])


def test_hotspot_already_enabled_recommendation(tmp_path: Path) -> None:
    mem = MemoryStore(tmp_path / "hotspot.db")
    orch = BandwidthOrchestrator(mem)
    items = [{"entity": "big.example.com", "bytes_total": 100 * 1024 * 1024, "bytes_background": 0, "rate_kbps": 100.0}]
    res = orch.analyze_snapshot(items, data_limit_mb=100.0, hotspot_mode=True)
    joined = " ".join(res["recommendations"]).lower()
    assert "already active" in joined
    assert "enable hotspot" not in joined
