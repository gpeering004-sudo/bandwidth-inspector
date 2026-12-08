"""LLM Advisor for Bandwidth Inspector.

Supports:
1. Optional Groq API with autonomous tool calling across local tools + real MCP servers
   (SQLite, restricted Filesystem, and consent-gated Fetch MCP).
2. Deterministic offline rule-based fallback when Groq is disabled, unconfigured,
   rate-limited, or consent is not granted.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from agent.memory import MemoryStore
from agent.tools import calculate_bandwidth_metrics, dns_ip_lookup, is_critical_system_process
from mcp_servers.client import call_mcp_tool

MAX_TOOL_ROUNDS = 2
MAX_TOOL_CALLS = 4
MIN_GROQ_INTERVAL_SEC = 3.0
_last_groq_call_ts: float = 0.0

MODE_LABELS = {
    "offline_rule_based": "Offline Rule-Based (Default)",
    "groq_api": "Groq Cloud AI (Tool-Calling)",
    "offline_rule_based_fallback": "Offline Rule-Based Fallback",
}


def offline_rule_based_explain(entity: str, stats: dict[str, Any]) -> str:
    """Deterministic offline explanation without any external API call."""
    bytes_total = int(stats.get("bytes_total") or stats.get("bytes") or 0)
    bytes_bg = int(stats.get("bytes_background") or stats.get("backgroundBytes") or 0)
    rate_kbps = float(stats.get("rate_kbps") or stats.get("lastRateKBps") or 0.0)
    entity_type = stats.get("entity_type", "website")
    classification = stats.get("data_classification", "Estimated")
    metrics = calculate_bandwidth_metrics(bytes_total, 60.0, bytes_bg)

    reasons = []
    if rate_kbps >= 512:
        reasons.append(f"sustained high throughput (~{rate_kbps:.1f} KB/s / {rate_kbps * 8 / 1000:.2f} Mbps)")
    if metrics["background_pct"] >= 40:
        reasons.append(f"{metrics['background_pct']}% of traffic occurred in the background")
    if any(k in entity.lower() for k in ("youtube", "netflix", "twitch", "video", "cdn", "stream")):
        reasons.append("streaming media / CDN delivery domain pattern")
    if entity_type == "process" and is_critical_system_process(entity):
        reasons.append("protected Windows system process (cannot be terminated)")

    if not reasons:
        reasons.append("normal web assets, API polling, or background sync")

    return (
        f"[Offline Rule-Based Analysis | {classification}] **{entity}** ({entity_type}) accounts for "
        f"{metrics['total_mb']} MB ({metrics['background_mb']} MB background). "
        f"Likely drivers: {'; '.join(reasons)}."
    )


def _build_groq_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "mcp_sqlite_query_usage_history",
                "description": "Query recent bandwidth usage records from local SQLite memory via MCP.",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "default": 10}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_sqlite_list_trusted_entities",
                "description": "List trusted websites and applications from local SQLite memory via MCP.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_sqlite_get_recent_alerts",
                "description": "Retrieve recent deduplicated bandwidth alerts from SQLite via MCP.",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "default": 10}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_filesystem_save_report_file",
                "description": "Save a Markdown or CSV investigation report to the sandboxed exports directory via MCP.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["filename", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_filesystem_list_exported_reports",
                "description": "List exported report files in the sandboxed exports directory via MCP.",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "mcp_fetch_url_headers",
                "description": "Fetch HTTP response headers for a public URL via Fetch MCP (only when user_consent is granted).",
                "parameters": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "dns_ip_lookup",
                "description": "Resolve a domain to an IP address and optional ASN metadata (only when user_consent is granted).",
                "parameters": {
                    "type": "object",
                    "properties": {"domain_or_ip": {"type": "string"}},
                    "required": ["domain_or_ip"],
                },
            },
        },
    ]


def _dispatch_tool_call(
    name: str,
    args: dict[str, Any],
    entity: str,
    user_consent: bool,
    memory: MemoryStore,
    export_dir: Path | str | None = None,
) -> dict[str, Any]:
    if name == "mcp_sqlite_query_usage_history":
        return call_mcp_tool("sqlite", "query_usage_history", {"limit": int(args.get("limit", 10))}, memory=memory, export_dir=export_dir)
    if name == "mcp_sqlite_list_trusted_entities":
        return call_mcp_tool("sqlite", "list_trusted_entities", {}, memory=memory, export_dir=export_dir)
    if name == "mcp_sqlite_get_recent_alerts":
        return call_mcp_tool("sqlite", "get_recent_alerts", {"limit": int(args.get("limit", 10))}, memory=memory, export_dir=export_dir)
    if name == "mcp_filesystem_save_report_file":
        return call_mcp_tool(
            "filesystem",
            "save_report_file",
            {"filename": str(args.get("filename", "investigation.md")), "content": str(args.get("content", ""))},
            memory=memory,
            export_dir=export_dir,
        )
    if name == "mcp_filesystem_list_exported_reports":
        return call_mcp_tool("filesystem", "list_exported_reports", {}, memory=memory, export_dir=export_dir)
    if name == "mcp_fetch_url_headers":
        url = str(args.get("url") or f"https://{entity}")
        return call_mcp_tool(
            "fetch",
            "fetch_url_headers",
            {"url": url, "user_consent": bool(user_consent)},
            memory=memory,
            export_dir=export_dir,
        )
    if name == "dns_ip_lookup":
        return dns_ip_lookup(str(args.get("domain_or_ip", entity)), user_consent=bool(user_consent), memory=memory)
    return {"error": f"Unknown tool: {name}"}


def explain_with_agent(
    entity: str,
    stats: dict[str, Any],
    memory: MemoryStore,
    use_groq: bool = False,
    user_consent: bool = False,
    groq_api_key: str | None = None,
    allow_env_key: bool = True,
    export_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Explain bandwidth behavior using Groq MCP tool-calling (if consented & configured) or offline fallback."""
    global _last_groq_call_ts

    api_key = groq_api_key or (os.getenv("GROQ_API_KEY", "") if allow_env_key else "")
    if not use_groq or not user_consent or not api_key:
        reason = "offline_mode" if not use_groq else ("consent_required" if not user_consent else "no_api_key")
        explanation = offline_rule_based_explain(entity, stats)
        memory.log_activity("llm", "offline_fallback", {"entity": entity, "reason": reason})
        return {
            "mode": "offline_rule_based",
            "mode_label": MODE_LABELS["offline_rule_based"],
            "explanation": explanation,
            "tool_calls": [],
        }

    # Rate-limit protection
    now = time.time()
    if (now - _last_groq_call_ts) < MIN_GROQ_INTERVAL_SEC:
        memory.log_activity("llm", "rate_limit_protection", {"entity": entity, "cooldown_sec": MIN_GROQ_INTERVAL_SEC})
        return {
            "mode": "offline_rule_based_fallback",
            "mode_label": MODE_LABELS["offline_rule_based_fallback"],
            "explanation": offline_rule_based_explain(entity, stats) + "\n\n*(Rate-limit protection: using offline fallback.)*",
            "tool_calls": [],
        }
    _last_groq_call_ts = now

    try:
        from groq import Groq

        client = Groq(api_key=api_key)
        tools = _build_groq_tools()
        model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are Bandwidth Inspector, a concise, privacy-first network analyst. "
                    "Use the available MCP tools (SQLite history/alerts/trusted, Filesystem report saving, Fetch headers) "
                    "when helpful to verify context before explaining. Never fabricate measurements, and always state "
                    "whether values are Measured, Estimated, or Simulated."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Investigate '{entity}' and provide a concise explanation and safe recommendations. "
                    f"Stats: {json.dumps(stats)}"
                ),
            },
        ]

        tool_calls_executed: list[dict[str, Any]] = []
        final_text = ""

        for _round in range(MAX_TOOL_ROUNDS):
            resp = client.chat.completions.create(
                model=model_name,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                max_tokens=360,
            )
            msg = resp.choices[0].message
            if not msg.tool_calls:
                final_text = msg.content or ""
                break

            messages.append(msg.model_dump())
            for tc in msg.tool_calls:
                if len(tool_calls_executed) >= MAX_TOOL_CALLS:
                    break
                args = json.loads(tc.function.arguments or "{}")
                tool_res = _dispatch_tool_call(
                    tc.function.name,
                    args,
                    entity=entity,
                    user_consent=user_consent,
                    memory=memory,
                    export_dir=export_dir,
                )
                tool_calls_executed.append({"tool": tc.function.name, "args": args, "result": tool_res})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(tool_res, default=str),
                })
        else:
            follow_up = client.chat.completions.create(
                model=model_name,
                messages=messages,
                max_tokens=360,
            )
            final_text = follow_up.choices[0].message.content or ""

        if not final_text:
            final_text = offline_rule_based_explain(entity, stats)

        memory.log_activity(
            "llm",
            "groq_response",
            {"entity": entity, "model": model_name, "tool_calls": len(tool_calls_executed)},
        )
        return {
            "mode": "groq_api",
            "mode_label": MODE_LABELS["groq_api"],
            "explanation": final_text,
            "tool_calls": tool_calls_executed,
        }
    except Exception as exc:
        memory.log_activity("llm", "groq_error_fallback", {"entity": entity, "error": str(exc)}, status="error")
        return {
            "mode": "offline_rule_based_fallback",
            "mode_label": MODE_LABELS["offline_rule_based_fallback"],
            "explanation": offline_rule_based_explain(entity, stats) + f"\n\n*(Groq unavailable: {exc})*",
            "tool_calls": [],
        }
