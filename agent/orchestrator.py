"""Autonomous Orchestration loop for Bandwidth Inspector.

Stages:
1. Monitor & Ingest telemetry
2. Trusted Memory Lookup & Anomaly Detection (spikes, background traffic, hotspot limits) with alert deduplication
3. Autonomous AI Investigation (with cooldown, bounded tool calls, and offline-by-default / consent-gated Groq)
4. Real MCP Execution (SQLite + sandboxed Filesystem report persistence)
5. Recommendations & Activity Log updates
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from agent.llm import explain_with_agent
from agent.memory import MemoryStore
from agent.tools import calculate_bandwidth_metrics, is_critical_system_process
from mcp_servers.client import call_mcp_tool

MAX_AUTO_INVESTIGATIONS_PER_CYCLE = 2


class BandwidthOrchestrator:
    """Coordinates autonomous monitoring, anomaly detection, investigation, MCP execution, and memory updates."""

    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory
        self._cooldowns: dict[str, float] = {}
        self._investigation_cooldowns: dict[str, float] = {}

    def analyze_snapshot(
        self,
        items: list[dict[str, Any]],
        spike_threshold_kbps: float = 512.0,
        data_limit_mb: float = 500.0,
        hotspot_mode: bool = False,
        cooldown_sec: int = 120,
        auto_investigate: bool = False,
        use_groq: bool = False,
        user_consent: bool = False,
        groq_api_key: str | None = None,
        allow_env_key: bool = True,
        investigation_cooldown_sec: int = 180,
        auto_mcp_persist: bool = True,
        export_dir: Path | str | None = None,
    ) -> dict[str, Any]:
        """Run one autonomous orchestration cycle over website or process telemetry."""
        eff_spike = max(64.0, spike_threshold_kbps * 0.4) if hotspot_mode else spike_threshold_kbps
        eff_limit = max(50.0, data_limit_mb * 0.4) if hotspot_mode else data_limit_mb

        self.memory.log_activity(
            "orchestration",
            "cycle_start",
            {
                "item_count": len(items),
                "effective_spike_kbps": eff_spike,
                "effective_limit_mb": eff_limit,
                "hotspot_mode": hotspot_mode,
                "auto_investigate": auto_investigate,
            },
        )

        anomalies: list[dict[str, Any]] = []
        recommendations: list[str] = []
        investigations: list[dict[str, Any]] = []
        mcp_executions: list[dict[str, Any]] = []
        anomaly_entities: dict[str, dict[str, Any]] = {}
        total_bytes = 0
        total_bg_bytes = 0

        for item in items:
            entity = str(item.get("entity") or item.get("domain") or item.get("name") or "unknown")
            entity_type = str(item.get("entity_type") or "website")
            bytes_total = int(item.get("bytes_total") or item.get("bytes") or 0)
            bytes_bg = int(item.get("bytes_background") or item.get("backgroundBytes") or 0)
            rate_kbps = float(item.get("rate_kbps") or item.get("lastRateKBps") or 0.0)
            classification = str(item.get("data_classification") or "Estimated")

            total_bytes += bytes_total
            total_bg_bytes += bytes_bg

            trusted = self.memory.is_trusted(entity)
            if trusted:
                self.memory.log_activity("memory", "trusted_skip", {"entity": entity})
                continue

            if rate_kbps >= eff_spike:
                alert_key = f"spike:{entity}"
                if self._can_alert(alert_key, cooldown_sec):
                    msg = f"{entity} is using {rate_kbps:.1f} KB/s (threshold {eff_spike:.0f} KB/s, {classification})."
                    self.memory.add_alert(
                        alert_id=f"{alert_key}_{int(time.time())}",
                        alert_type="Bandwidth Spike",
                        entity=entity,
                        severity="high",
                        message=msg,
                        data_classification=classification,
                    )
                    anomalies.append({
                        "entity": entity,
                        "type": "Bandwidth Spike",
                        "rate_kbps": rate_kbps,
                        "message": msg,
                        "data_classification": classification,
                    })
                    anomaly_entities[entity] = {
                        "entity_type": entity_type,
                        "bytes_total": bytes_total,
                        "bytes_background": bytes_bg,
                        "rate_kbps": rate_kbps,
                        "data_classification": classification,
                    }
                    if entity_type == "process" and is_critical_system_process(entity):
                        recommendations.append(
                            f"System process '{entity}' showed activity, but it is protected for Windows stability."
                        )
                    else:
                        recommendations.append(
                            f"'{entity}' is using high bandwidth (~{rate_kbps:.1f} KB/s). Pause video/downloads, close unused tabs, or mark it as Trusted if expected."
                        )

            metrics = calculate_bandwidth_metrics(bytes_total, 60.0, bytes_bg)
            if metrics["background_pct"] >= 50.0 and bytes_bg >= 1_048_576:
                alert_key = f"bg:{entity}"
                if self._can_alert(alert_key, cooldown_sec):
                    msg = f"{entity} generated {metrics['background_mb']} MB ({metrics['background_pct']}%, {classification}) in the background."
                    self.memory.add_alert(
                        alert_id=f"{alert_key}_{int(time.time())}",
                        alert_type="Background Traffic",
                        entity=entity,
                        severity="medium",
                        message=msg,
                        data_classification=classification,
                    )
                    anomalies.append({
                        "entity": entity,
                        "type": "Background Traffic",
                        "message": msg,
                        "data_classification": classification,
                    })
                    anomaly_entities.setdefault(
                        entity,
                        {
                            "entity_type": entity_type,
                            "bytes_total": bytes_total,
                            "bytes_background": bytes_bg,
                            "rate_kbps": rate_kbps,
                            "data_classification": classification,
                        },
                    )
                    recommendations.append(f"Background activity detected for `{entity}`. Close or mute inactive tabs/apps.")

        total_mb = total_bytes / (1024 * 1024)
        if total_mb >= eff_limit:
            alert_key = "limit:session"
            if self._can_alert(alert_key, cooldown_sec):
                msg = f"Session usage ({total_mb:.1f} MB) exceeded {eff_limit:.0f} MB limit."
                self.memory.add_alert(
                    alert_id=f"{alert_key}_{int(time.time())}",
                    alert_type="Data Limit Reached",
                    entity="session",
                    severity="high",
                    message=msg,
                    data_classification="Estimated",
                )
                anomalies.append({"entity": "session", "type": "Data Limit Reached", "message": msg, "data_classification": "Estimated"})
                if hotspot_mode:
                    recommendations.append(
                        "Hotspot Data-Saving Mode is already active — pause heavy downloads or close background tabs to stay under your limit."
                    )
                else:
                    recommendations.append("Enable Hotspot Data-Saving Mode or pause heavy downloads to reduce data usage.")

        # Autonomous AI Investigation + Real MCP Execution (bounded + cooldown-protected)
        if auto_investigate and anomaly_entities:
            for entity, stats in list(anomaly_entities.items())[:MAX_AUTO_INVESTIGATIONS_PER_CYCLE]:
                if not self._can_investigate(entity, investigation_cooldown_sec):
                    self.memory.log_activity("orchestration", "investigation_deduplicated", {"entity": entity})
                    continue

                self.memory.record_usage(
                    source="orchestrator",
                    entity=entity,
                    entity_type=stats["entity_type"],
                    bytes_total=stats["bytes_total"],
                    bytes_background=stats["bytes_background"],
                    rate_kbps=stats["rate_kbps"],
                    data_classification=stats["data_classification"],
                )

                ai_res = explain_with_agent(
                    entity=entity,
                    stats=stats,
                    memory=self.memory,
                    use_groq=use_groq,
                    user_consent=user_consent,
                    groq_api_key=groq_api_key,
                    allow_env_key=allow_env_key,
                    export_dir=export_dir,
                )
                investigations.append({"entity": entity, **ai_res})

                if auto_mcp_persist:
                    try:
                        alerts_mcp = call_mcp_tool(
                            "sqlite",
                            "get_recent_alerts",
                            {"limit": 5},
                            memory=self.memory,
                            export_dir=export_dir,
                        )
                        mcp_executions.append(alerts_mcp)

                        report_md = (
                            f"# Autonomous Anomaly Investigation: {entity}\n\n"
                            f"- **Mode:** {ai_res.get('mode_label', ai_res.get('mode'))}\n"
                            f"- **Classification:** {stats['data_classification']}\n"
                            f"- **Rate:** {stats['rate_kbps']} KB/s\n\n"
                            f"## Analysis\n{ai_res['explanation']}\n"
                        )
                        safe_name = f"anomaly_{''.join(c if c.isalnum() else '_' for c in entity)[:32]}.md"
                        save_mcp = call_mcp_tool(
                            "filesystem",
                            "save_report_file",
                            {"filename": safe_name, "content": report_md},
                            memory=self.memory,
                            export_dir=export_dir,
                        )
                        mcp_executions.append(save_mcp)
                    except Exception as exc:
                        self.memory.log_activity("mcp", "auto_persist_error", {"entity": entity, "error": str(exc)}, status="error")

        self.memory.log_activity(
            "orchestration",
            "cycle_complete",
            {
                "anomalies_found": len(anomalies),
                "recommendations_count": len(recommendations),
                "investigations_count": len(investigations),
                "mcp_executions_count": len(mcp_executions),
            },
        )

        return {
            "total_mb": round(total_mb, 2),
            "background_mb": round(total_bg_bytes / (1024 * 1024), 2),
            "anomalies": anomalies,
            "recommendations": recommendations,
            "investigations": investigations,
            "mcp_executions": mcp_executions,
        }

    def _can_alert(self, key: str, cooldown_sec: int) -> bool:
        now = time.time()
        last = self._cooldowns.get(key)
        if last is not None and (now - last) < cooldown_sec:
            return False
        self._cooldowns[key] = now
        return True

    def _can_investigate(self, entity: str, cooldown_sec: int) -> bool:
        now = time.time()
        last = self._investigation_cooldowns.get(entity)
        if last is not None and (now - last) < cooldown_sec:
            return False
        self._investigation_cooldowns[entity] = now
        return True
