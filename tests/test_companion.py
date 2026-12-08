"""Tests for FastAPI Local Companion endpoints and critical process protection."""

from __future__ import annotations

import os
from fastapi.testclient import TestClient

from companion.server import app

client = TestClient(app)


def test_health_and_system_sample() -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    s = client.get("/api/system/sample")
    assert s.status_code == 200
    body = s.json()
    assert body["system_nic"]["data_classification"] == "Measured"
    assert body["system_nic"]["background_traffic"] == "Unavailable"
    assert "session_total_bytes" in body["system_nic"]
    assert "session_total_mb" in body["system_nic"]

    # Pause / Resume / Reset controls
    p = client.post("/api/system/control", json={"action": "pause"})
    assert p.status_code == 200 and p.json()["paused"] is True
    paused_sample = client.get("/api/system/sample").json()
    assert paused_sample["paused"] is True

    res = client.post("/api/system/control", json={"action": "resume"})
    assert res.status_code == 200 and res.json()["paused"] is False

    rst = client.post("/api/system/control", json={"action": "reset"})
    assert rst.status_code == 200 and rst.json()["reset"] is True


def test_extension_ingest() -> None:
    payload = {
        "source": "chrome_mv3_extension",
        "data_classification": "Estimated",
        "timestamp": 1700000000.0,
        "total_bytes": 10_000_000,
        "background_bytes": 2_000_000,
        "domains": [{"domain": "example.org", "bytes": 10_000_000, "backgroundBytes": 2_000_000, "lastRateKBps": 700.0}],
    }
    r = client.post("/api/extension/ingest", json=payload)
    assert r.status_code == 200
    assert r.json()["status"] == "ingested"

    # Duplicate cumulative snapshot must be deduplicated
    r_dup = client.post("/api/extension/ingest", json=payload)
    assert r_dup.status_code == 200
    assert r_dup.json()["status"] == "deduplicated"

    latest = client.get("/api/extension/latest")
    assert latest.status_code == 200
    body = latest.json()
    assert body["connected"] is True
    assert "age_seconds" in body
    assert body["stale"] is False


def test_terminate_endpoint_removed() -> None:
    r = client.post("/api/system/terminate", json={"pid": os.getpid(), "confirmed": True})
    assert r.status_code in (404, 405)
