"""FastAPI Local Windows Companion for Bandwidth Inspector.

Runs locally on 127.0.0.1:8765. Provides:
- System-wide & per-process network inspection
- Chrome MV3 extension telemetry ingestion
- Real MCP client-server execution (SQLite, restricted Filesystem, optional Fetch)
- Agentic AI orchestration, explanation, and activity log
- Critical system process protection & confirmation-gated termination
"""

from __future__ import annotations

import os
from typing import Any

import psutil
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent.llm import explain_with_agent
from agent.memory import MemoryStore
from agent.orchestrator import BandwidthOrchestrator
from agent.tools import dns_ip_lookup, is_critical_system_process
from companion.monitor import SystemNetworkMonitor
from mcp_servers.client import call_mcp_tool_async

load_dotenv()

app = FastAPI(title="Bandwidth Inspector Local Companion", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
    ],
    allow_origin_regex=r"^(chrome-extension|moz-extension)://[a-zA-Z0-9_-]+$",
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

memory = MemoryStore()
orchestrator = BandwidthOrchestrator(memory)
sys_monitor = SystemNetworkMonitor()
latest_extension_snapshot: dict[str, Any] = {}
_last_ingested_key: tuple[float, int] | None = None
_last_ingested_ts: float = 0.0


class ExtensionIngestPayload(BaseModel):
    source: str = "chrome_mv3_extension"
    data_classification: str = "Estimated"
    timestamp: float
    monitoring_state: str = "active"
    total_bytes: int = 0
    background_bytes: int = 0
    domains: list[dict[str, Any]] = Field(default_factory=list)
    tabs: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[dict[str, Any]] = Field(default_factory=list)


class ExplainRequest(BaseModel):
    entity: str
    stats: dict[str, Any] = Field(default_factory=dict)
    use_groq: bool = False
    user_consent: bool = False


class DnsLookupRequest(BaseModel):
    target: str
    user_consent: bool = False


class McpCallRequest(BaseModel):
    server: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class TerminateProcessRequest(BaseModel):
    pid: int
    confirmed: bool = False


class SystemControlRequest(BaseModel):
    action: str  # "pause" | "resume" | "reset"


class EtwConfigRequest(BaseModel):
    enable: bool
    user_consent: bool = False


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "bandwidth-inspector-companion",
        "groq_configured": bool(os.getenv("GROQ_API_KEY")),
        "mcp_servers": ["sqlite", "filesystem", "fetch"],
        "etw_status": sys_monitor.etw.status,
    }


@app.get("/api/system/sample")
def get_system_sample() -> dict[str, Any]:
    return sys_monitor.sample()


@app.post("/api/system/control")
def control_system_monitor(req: SystemControlRequest) -> dict[str, Any]:
    act = req.action.strip().lower()
    if act == "pause":
        return sys_monitor.set_paused(True)
    if act == "resume":
        return sys_monitor.set_paused(False)
    if act == "reset":
        return sys_monitor.reset_session()
    raise HTTPException(status_code=400, detail="Unsupported action. Use pause, resume, or reset.")


@app.post("/api/system/etw")
def configure_etw(req: EtwConfigRequest) -> dict[str, Any]:
    res = sys_monitor.configure_etw(req.enable, user_consent=req.user_consent)
    memory.log_activity("system", "configure_etw", {"enable": req.enable, "result": res.get("status")})
    return res


@app.post("/api/extension/ingest")
def ingest_extension(payload: ExtensionIngestPayload) -> dict[str, Any]:
    global latest_extension_snapshot, _last_ingested_key, _last_ingested_ts
    import time

    now = time.time()
    snap_key = (float(payload.timestamp), int(payload.total_bytes))
    is_duplicate = _last_ingested_key == snap_key

    data = payload.model_dump()
    data["received_at"] = now
    latest_extension_snapshot = data
    _last_ingested_ts = now

    if is_duplicate:
        return {"status": "deduplicated", "received_at": now, "analysis": {"anomalies": [], "recommendations": []}}

    _last_ingested_key = snap_key
    for d in payload.domains[:15]:
        memory.record_usage(
            source=payload.source,
            entity=str(d.get("domain", "unknown")),
            entity_type="website",
            bytes_total=int(d.get("bytes", 0)),
            bytes_background=int(d.get("backgroundBytes", 0)),
            rate_kbps=float(d.get("lastRateKBps", 0.0)),
            data_classification=payload.data_classification,
        )
    analysis = orchestrator.analyze_snapshot(payload.domains)
    return {"status": "ingested", "received_at": now, "analysis": analysis}


@app.get("/api/extension/latest")
def get_latest_extension() -> dict[str, Any]:
    import time

    if not latest_extension_snapshot:
        return {"status": "no_extension_data_yet", "connected": True, "stale": False}
    age_sec = max(0.0, time.time() - _last_ingested_ts) if _last_ingested_ts > 0 else 0.0
    return {
        **latest_extension_snapshot,
        "connected": True,
        "age_seconds": round(age_sec, 1),
        "stale": age_sec > 15.0,
    }


@app.post("/api/agent/explain")
def api_explain(req: ExplainRequest) -> dict[str, Any]:
    return explain_with_agent(
        entity=req.entity,
        stats=req.stats,
        memory=memory,
        use_groq=req.use_groq,
        user_consent=req.user_consent,
    )


@app.post("/api/tools/dns")
def api_dns(req: DnsLookupRequest) -> dict[str, Any]:
    return dns_ip_lookup(req.target, user_consent=req.user_consent, memory=memory)


@app.post("/api/mcp/call")
async def api_mcp_call(req: McpCallRequest) -> dict[str, Any]:
    try:
        return await call_mcp_tool_async(req.server, req.tool, req.arguments, memory=memory)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/agent/activity")
def api_activity(limit: int = 100) -> list[dict[str, Any]]:
    return memory.get_activity_log(limit=limit)
