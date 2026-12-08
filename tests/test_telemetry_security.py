"""Tests for isolated telemetry service authentication, ingest hardening, consent, and installer safety."""

from __future__ import annotations

import ast
import time
from pathlib import Path

from fastapi.testclient import TestClient

from companion import security
from companion.telemetry_app import app as telemetry_app
from companion.tray import BandwidthTrayApp
from companion.windows_service import check_port_available


def test_telemetry_api_authentication_and_consent_persistence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("BI_TOKEN_PATH", str(tmp_path / "companion.token"))
    monkeypatch.setenv("BI_CONSENT_PATH", str(tmp_path / "etw_consent.json"))

    client = TestClient(telemetry_app)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["auth_required"] is True

    # Sensitive read, ingest & mutating endpoints must reject unauthenticated requests with 401
    assert client.get("/api/system/sample").status_code == 401
    assert client.get("/api/extension/latest").status_code == 401
    assert client.post("/api/system/control", json={"action": "pause"}).status_code == 401
    assert client.post("/api/system/etw", json={"enable": True, "user_consent": True}).status_code == 401
    assert client.post("/api/extension/ingest", json={"timestamp": 1.0}).status_code == 401
    assert client.post("/api/system/terminate", json={"pid": 1, "confirmed": True}).status_code == 404

    tok = security.ensure_companion_token()
    headers = {"X-BI-Token": tok}

    s = client.get("/api/system/sample", headers=headers)
    assert s.status_code == 200
    assert s.json()["system_nic"]["data_classification"] == "Measured"

    r_grant = client.post("/api/system/etw", json={"enable": True, "user_consent": True}, headers=headers)
    assert r_grant.status_code == 200
    assert security.get_persisted_etw_consent()["consented"] is True

    r_revoke = client.post("/api/system/etw", json={"enable": False, "revoke_consent": True}, headers=headers)
    assert r_revoke.status_code == 200
    assert r_revoke.json()["status"] == "consent_revoked"
    assert security.get_persisted_etw_consent()["consented"] is False


def test_extension_ingest_validation_size_and_rate_limit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("BI_TOKEN_PATH", str(tmp_path / "companion.token"))
    import companion.telemetry_app as tapp

    tapp._last_ingest_attempt_ts = 0.0
    client = TestClient(telemetry_app)
    tok = security.ensure_companion_token()
    headers = {"X-BI-Token": tok}

    # Authenticated valid ingest
    r1 = client.post(
        "/api/extension/ingest",
        json={"timestamp": time.time(), "total_bytes": 1000, "domains": [{"domain": "example.com", "bytes": 1000}]},
        headers=headers,
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "ingested"

    # Immediate second call within 2s hits rate limit (429)
    r2 = client.post(
        "/api/extension/ingest",
        json={"timestamp": time.time(), "total_bytes": 2000, "domains": []},
        headers=headers,
    )
    assert r2.status_code == 429

    # Oversized Content-Length (>256 KB) rejected with 413
    r_big = client.post(
        "/api/extension/ingest",
        json={"timestamp": time.time(), "total_bytes": 10},
        headers={**headers, "Content-Length": "300000"},
    )
    assert r_big.status_code == 413

    # CORS preflight from chrome-extension:// and moz-extension:// must succeed (200)
    for origin in ("chrome-extension://abcdefghijklmnop", "moz-extension://1234-abcd"):
        pre = client.options(
            "/api/extension/ingest",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-bi-token",
            },
        )
        assert pre.status_code == 200
        assert pre.headers.get("access-control-allow-origin") == origin


def test_telemetry_app_privilege_isolation() -> None:
    tree = ast.parse(Path("companion/telemetry_app.py").read_text(encoding="utf-8"))
    imported_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)

    for mod in imported_modules:
        assert not mod.startswith(("groq", "agent.llm", "agent.orchestrator", "mcp_servers", "streamlit"))


def test_safe_port_check_tray_menu_and_installer_hardening() -> None:
    ok, msg = check_port_available(8765)
    assert isinstance(ok, bool) and isinstance(msg, str)

    tray = BandwidthTrayApp()
    menu = tray.build_menu()
    labels = [item.text for item in menu.items if getattr(item, "text", None)]
    assert {"Open Dashboard", "Start / Resume", "Pause", "Stop", "Exit"}.issubset(set(labels))

    svc_src = Path("companion/windows_service.py").read_text(encoding="utf-8")
    assert "StartServiceCtrlDispatcher" in svc_src

    inst_src = Path("installer/install.ps1").read_text(encoding="utf-8")
    assert "Invoke-Rollback" in inst_src
    assert "${CurrentUser}:(OI)(CI)RX" in inst_src


def test_portable_launcher_duplicate_guard_and_runtime_dir(monkeypatch) -> None:
    from companion import portable_launcher

    monkeypatch.setattr(portable_launcher, "_is_up", lambda _url: True)
    opened: list[str] = []
    monkeypatch.setattr(portable_launcher.webbrowser, "open", lambda u: opened.append(u) or True)
    assert portable_launcher.main() == 0
    assert opened == ["http://localhost:8501"]
    assert portable_launcher._runtime_dir().exists()
