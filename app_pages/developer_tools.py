"""Advanced / Developer Tools — Manual MCP, Activity Log, Companion & Architecture."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json

import httpx
import pandas as pd
import streamlit as st

from companion.security import load_companion_token
from mcp_servers.client import call_mcp_tool

COMPANION_URL = "http://127.0.0.1:8765"


def _dev_companion_headers() -> dict[str, str]:
    if st.session_state.is_public_mode:
        return {}
    tok = load_companion_token()
    return {"X-BI-Token": tok} if tok else {}

TOOL_TEMPLATES: dict[str, dict[str, str]] = {
    "sqlite": {
        "query_usage_history": '{\n  "limit": 10\n}',
        "list_trusted_entities": "{}",
        "get_recent_alerts": '{\n  "limit": 10\n}',
    },
    "filesystem": {
        "list_exported_reports": "{}",
        "save_report_file": '{\n  "filename": "bandwidth_summary.md",\n  "content": "# Bandwidth Summary\\nGenerated via MCP."\n}',
    },
    "fetch": {
        "fetch_url_headers": '{\n  "url": "https://example.com",\n  "user_consent": true\n}',
    },
}

st.title("Advanced / Developer Tools", icon=":material/terminal:", anchor=False)
st.caption("Manual MCP execution, full Agent Activity Log, Windows Local Companion diagnostics, and system architecture.")

memory = st.session_state.memory

companion_online = False
companion_health: dict = {}
if not st.session_state.is_public_mode:
    try:
        r = httpx.get(f"{COMPANION_URL}/health", timeout=0.8)
        if r.status_code == 200:
            companion_online = True
            companion_health = r.json()
    except Exception:
        pass

tab_mcp, tab_log, tab_comp, tab_arch = st.tabs([
    ":material/hub: Manual MCP Tools",
    ":material/receipt_long: Agent Activity Log",
    ":material/computer: Windows Companion",
    ":material/architecture: Architecture & Status",
])

with tab_mcp:
    with st.container(border=True):
        st.subheader("Execute Real MCP Tool (stdio)", anchor=False)
        server_choices = ["sqlite", "filesystem"] if st.session_state.is_public_mode else ["sqlite", "filesystem", "fetch"]
        server = st.segmented_control("MCP Server", server_choices, default="sqlite", key="dev_mcp_server")
        tool = st.selectbox("Tool", options=list(TOOL_TEMPLATES[server].keys()), key="dev_mcp_tool")
        args_str = st.text_area(
            "JSON arguments",
            value=TOOL_TEMPLATES[server][tool],
            height=110,
            key=f"mcp_args_{server}_{tool}",
        )
        if st.button("Run MCP Tool", type="primary", icon=":material/play_circle:"):
            try:
                args = json.loads(args_str or "{}")
                res = call_mcp_tool(
                    server,
                    tool,
                    args,
                    memory=memory,
                    export_dir=st.session_state.export_dir,
                )
                st.json(res)
            except Exception as exc:
                st.error(f"MCP execution failed: {exc}")

with tab_log:
    with st.container(border=True):
        st.subheader("Agent Activity Log (Tools, Memory, Orchestration, MCP, LLM)", anchor=False)
        logs = memory.get_activity_log(limit=80)
        if logs:
            log_df = pd.DataFrame(logs)
            log_df["timestamp"] = [dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") for ts in log_df["ts"]]
            st.dataframe(
                log_df[["timestamp", "category", "action", "status", "details"]],
                hide_index=True,
                width="stretch",
                alt="Real-time agent activity log",
            )
        else:
            st.caption("No agent activity recorded yet.")

with tab_comp:
    with st.container(border=True):
        st.subheader("Windows Local Companion & Per-Process Sockets", anchor=False)
        if st.session_state.is_public_mode:
            st.info(
                "Running in **Public Multi-User Mode**: local companion probing and OS process controls are disabled for security.",
                title="Public Session Isolation Active",
            )
        elif companion_online:
            st.success(f"Companion Online at `{COMPANION_URL}` — Service status: {companion_health.get('status')}")
            sample = httpx.get(f"{COMPANION_URL}/api/system/sample", headers=_dev_companion_headers(), timeout=2.0).json()
            procs = sample.get("processes", [])
            if procs:
                df = pd.DataFrame(procs)
                st.dataframe(
                    df[["pid", "name", "connections", "established", "protected_system_process"]],
                    hide_index=True,
                    width="stretch",
                    alt="Active Windows processes with network sockets",
                )
            st.caption("Per-process NIC byte totals are **Unavailable** without ETW/Npcap driver capture. Critical Windows system processes are protected.")
        else:
            st.info(
                "Companion is offline. Launch `BandwidthInspectorPortable.exe` (or the Windows Telemetry Service) for local OS NIC & socket monitoring.",
                title="Companion Offline",
            )

with tab_arch:
    with st.container(border=True):
        st.subheader("System & Agentic AI Architecture", anchor=False)
        st.mermaid_chart(
            """
            flowchart LR
                EXT["Chrome/Edge/Firefox MV3 Extension<br/>(Estimated Website & Tab Bytes)"] -->|Copy Snapshot / Local Sync| UI["Public Streamlit Dashboard<br/>(Client Speed Test + Isolated Sessions)"]
                EXT -->|Optional Local Sync| COMP["Windows Local Companion<br/>(FastAPI 127.0.0.1:8765)"]
                COMP --> MON["psutil NIC & Sockets<br/>(Measured NIC Totals)"]
                UI --> ORCH["Agent Orchestrator<br/>(Detect -> Memory -> AI -> MCP -> Recommend)"]
                COMP --> ORCH
                ORCH --> MEM["SQLite Memory<br/>(Session-Isolated History, Trusted, Activity Log)"]
                ORCH --> LLM["Groq Tool-Calling LLM<br/>(Consent-Gated + Offline Default)"]
                LLM --> MCP["Real MCP Client (stdio)"]
                ORCH --> MCP
                MCP --> M1["SQLite MCP Server"]
                MCP --> M2["Sandboxed Filesystem MCP"]
                MCP --> M3["Fetch MCP (Consent + SSRF Guard)"]
            """,
            alt="Bandwidth Inspector architecture diagram",
        )

    status_rows = [
        {"Component": "Chrome/Edge & Firefox MV3 Extensions", "Status": "Ready (dist/*.zip)", "Data Classification": "Estimated"},
        {"Component": "Client-Side Speed & Latency Test", "Status": "Ready (Browser JS fetch timing)", "Data Classification": "Measured (Client Browser)"},
        {"Component": "Autonomous Orchestrator", "Status": "Active (Offline Default + Dedup/Cooldown)", "Data Classification": "Local State"},
        {"Component": "Groq Cloud LLM (with MCP Tool-Calling)", "Status": "Optional (Consent + API Key + Rate-Limit Guard)", "Data Classification": "External AI (Opt-in)"},
        {"Component": "MCP SDK (SQLite, Sandboxed Filesystem, Fetch)", "Status": "Installed" if importlib.util.find_spec("mcp") else "Missing", "Data Classification": "Local MCP"},
        {"Component": "Windows Local Companion", "Status": "Disabled (Public Mode)" if st.session_state.is_public_mode else ("Online" if companion_online else "Offline / Optional"), "Data Classification": "Measured (OS NIC) / Unavailable (Per-Process Bytes)"},
    ]
    with st.container(border=True):
        st.subheader("Component Status & Data Provenance", anchor=False)
        st.dataframe(pd.DataFrame(status_rows), hide_index=True, width="stretch", alt="Component status matrix")
        st.markdown(
            """
- **Measured**: Direct client-side browser `fetch()` speed/latency tests or OS-level `psutil` NIC interface counters.
- **Estimated**: Browser MV3 `webRequest` estimates derived from `Content-Length` headers and heuristics.
- **Unavailable**: Per-process NIC byte totals without ETW/Npcap, and local companion metrics on public cloud.
- **Simulated**: Synthetic traffic generated only in **Interactive Demo (Simulated)**.
            """
        )
