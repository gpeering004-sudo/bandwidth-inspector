"""Isolated Privileged Telemetry Service for Bandwidth Inspector.

Runs ONLY OS network monitoring (psutil + consent-gated Windows ETW) and
authenticated local extension telemetry ingestion on 127.0.0.1:8765.
Strictly isolated from AI, Groq, MCP, and Streamlit.
Does NOT expose any process termination endpoints.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from companion.monitor import SystemNetworkMonitor
from companion.security import (
    ensure_companion_token,
    get_persisted_etw_consent,
    set_persisted_etw_consent,
    verify_companion_token,
)

MAX_INGEST_BYTES = 262_144  # 256 KB
INGEST_MIN_INTERVAL_SEC = 2.0

sys_monitor = SystemNetworkMonitor()
latest_extension_snapshot: dict[str, Any] = {}
_last_ingested_key: tuple[float, int] | None = None
_last_ingested_ts: float = 0.0
_last_ingest_attempt_ts: float = 0.0


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_companion_token()
    consent = get_persisted_etw_consent()
    if consent.get("consented") and sys_monitor._capabilities.get("is_admin"):
        sys_monitor.configure_etw(True, user_consent=True)
    yield
    if sys_monitor.etw.is_running:
        sys_monitor.etw.stop()


app = FastAPI(
    title="Bandwidth Inspector Telemetry Service",
    version="2.0.0",
    lifespan=lifespan,
)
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


class ExtensionIngestPayload(BaseModel):
    source: str = Field(default="chrome_mv3_extension", max_length=64)
    data_classification: str = Field(default="Estimated", max_length=64)
    timestamp: float
    monitoring_state: str = Field(default="active", max_length=32)
    total_bytes: int = Field(default=0, ge=0)
    background_bytes: int = Field(default=0, ge=0)
    domains: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    tabs: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    alerts: list[dict[str, Any]] = Field(default_factory=list, max_length=30)


class SystemControlRequest(BaseModel):
    action: str  # "pause" | "resume" | "reset"


class EtwConfigRequest(BaseModel):
    enable: bool
    user_consent: bool = False
    revoke_consent: bool = False


@app.get("/health")
def health() -> dict[str, Any]:
    consent = get_persisted_etw_consent()
    return {
        "status": "ok",
        "service": "bandwidth-inspector-telemetry",
        "etw_status": sys_monitor.etw.status,
        "etw_consented": consent["consented"],
        "auth_required": True,
    }


@app.get("/api/system/sample", dependencies=[Depends(verify_companion_token)])
def get_system_sample() -> dict[str, Any]:
    sample = sys_monitor.sample()
    sample["etw_consented"] = get_persisted_etw_consent()["consented"]
    return sample


@app.post("/api/system/control", dependencies=[Depends(verify_companion_token)])
def control_system_monitor(req: SystemControlRequest) -> dict[str, Any]:
    act = req.action.strip().lower()
    if act == "pause":
        return sys_monitor.set_paused(True)
    if act == "resume":
        return sys_monitor.set_paused(False)
    if act == "reset":
        return sys_monitor.reset_session()
    raise HTTPException(status_code=400, detail="Unsupported action. Use pause, resume, or reset.")


@app.post("/api/system/etw", dependencies=[Depends(verify_companion_token)])
def configure_etw(req: EtwConfigRequest) -> dict[str, Any]:
    if req.revoke_consent:
        set_persisted_etw_consent(False)
        sys_monitor.configure_etw(False, user_consent=False)
        return {"status": "consent_revoked", "etw_consented": False}

    if req.enable:
        if not req.user_consent:
            return {"status": "consent_required", "message": "Explicit user consent is required."}
        set_persisted_etw_consent(True)
        res = sys_monitor.configure_etw(True, user_consent=True)
        return {**res, "etw_consented": True}

    sys_monitor.configure_etw(False, user_consent=False)
    return {"status": "stopped", "etw_consented": get_persisted_etw_consent()["consented"]}


@app.post("/api/extension/ingest", dependencies=[Depends(verify_companion_token)])
async def ingest_extension(request: Request, payload: ExtensionIngestPayload) -> dict[str, Any]:
    global latest_extension_snapshot, _last_ingested_key, _last_ingested_ts, _last_ingest_attempt_ts

    content_len = request.headers.get("content-length")
    if content_len and int(content_len) > MAX_INGEST_BYTES:
        raise HTTPException(status_code=413, detail="Payload exceeds 256 KB limit.")

    now = time.time()
    if (now - _last_ingest_attempt_ts) < INGEST_MIN_INTERVAL_SEC:
        raise HTTPException(status_code=429, detail="Rate limit exceeded: max 1 snapshot per 2 seconds.")
    _last_ingest_attempt_ts = now

    snap_key = (float(payload.timestamp), int(payload.total_bytes))
    is_duplicate = _last_ingested_key == snap_key

    data = payload.model_dump()
    data["received_at"] = now
    latest_extension_snapshot = data
    _last_ingested_ts = now

    if is_duplicate:
        return {"status": "deduplicated", "received_at": now}

    _last_ingested_key = snap_key
    return {"status": "ingested", "received_at": now}


@app.get("/api/extension/latest", dependencies=[Depends(verify_companion_token)])
def get_latest_extension() -> dict[str, Any]:
    if not latest_extension_snapshot:
        return {"status": "no_extension_data_yet", "connected": True, "stale": False}
    age_sec = max(0.0, time.time() - _last_ingested_ts) if _last_ingested_ts > 0 else 0.0
    return {
        **latest_extension_snapshot,
        "connected": True,
        "age_seconds": round(age_sec, 1),
        "stale": age_sec > 15.0,
    }
