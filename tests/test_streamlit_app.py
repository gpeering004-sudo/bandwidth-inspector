"""Headless Streamlit AppTest verification for all 6 pages in both Local and Public Cloud modes."""

from __future__ import annotations

from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")

ALL_PAGES = (
    "app_pages/welcome.py",
    "app_pages/downloads_setup.py",
    "app_pages/live_dashboard.py",
    "app_pages/ai_assistant.py",
    "app_pages/usage_history.py",
    "app_pages/settings.py",
    "app_pages/developer_tools.py",
)


def test_streamlit_app_boots_cleanly() -> None:
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception
    assert len(at.title) >= 1


def test_all_six_pages_render_local_mode() -> None:
    for page in ALL_PAGES:
        at = AppTest.from_file(APP_PATH, default_timeout=15)
        at.run()
        at.switch_page(page).run()
        assert not at.exception, f"Exception on {page}: {at.exception}"


def test_cloud_mode_isolation_and_all_six_pages(monkeypatch) -> None:
    monkeypatch.setenv("BI_PUBLIC_MODE", "true")
    for page in ALL_PAGES:
        at = AppTest.from_file(APP_PATH, default_timeout=15)
        at.run()
        assert at.session_state["is_public_mode"] is True
        assert "sessions" in str(at.session_state["memory"].db_path)
        assert "sessions" in str(at.session_state["export_dir"])
        at.switch_page(page).run()
        assert not at.exception, f"Cloud mode exception on {page}: {at.exception}"


def test_requirements_linux_compatible() -> None:
    reqs = Path("requirements.txt").read_text(encoding="utf-8").lower()
    for win_pkg in ("pywin32", "pyinstaller", "pystray", "winsdk"):
        assert win_pkg not in reqs


def test_cloud_pairing_controls_generate_regenerate_disconnect(monkeypatch) -> None:
    monkeypatch.setenv("BI_PUBLIC_MODE", "true")
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    at.switch_page("app_pages/live_dashboard.py").run()
    assert not at.exception

    # Click Generate Token
    gen_btn = next(b for b in at.button if b.label == "Generate Token")
    gen_btn.click().run()
    assert not at.exception
    tok1 = at.session_state["cloud_pair_token"]
    assert tok1 and len(tok1) >= 20
    # Token is hidden by default and revealed only on Show Token
    assert at.session_state["show_cloud_token"] is False if "show_cloud_token" in at.session_state else True
    assert any("•" in c.value for c in at.code)
    assert all(tok1 not in c.value for c in at.code)

    show_btn = next(b for b in at.button if b.label == "Show Token")
    show_btn.click().run()
    assert not at.exception
    assert any(tok1 in c.value for c in at.code)

    # Click Regenerate Token (re-hides token)
    regen_btn = next(b for b in at.button if b.label == "Regenerate Token")
    regen_btn.click().run()
    assert not at.exception
    tok2 = at.session_state["cloud_pair_token"]
    assert tok2 and tok2 != tok1
    assert all(tok2 not in c.value for c in at.code)

    # Click Disconnect
    disc_btn = next(b for b in at.button if b.label == "Disconnect")
    disc_btn.click().run()
    assert not at.exception
    assert at.session_state["cloud_pair_token"] is None


def test_cloud_os_mode_gated_and_no_double_counting(monkeypatch) -> None:
    monkeypatch.setenv("BI_PUBLIC_MODE", "true")
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    at.switch_page("app_pages/live_dashboard.py").run()
    assert not at.exception

    # Local Companion (OS) should NOT be offered in Cloud Mode until authenticated companion connects
    assert "Local Companion (OS)" not in at.segmented_control[0].options

    # Simulate authenticated cloud-bridged companion OS sample
    at.session_state["cloud_pair_token"] = "test-cloud-token-1234567890"
    at.session_state["cloud_pair_expires_at"] = 9_999_999_999.0
    at.session_state["cloud_os_connected"] = True
    at.session_state["cloud_os_status"] = "connected"
    at.session_state["cloud_os_last_sync"] = 1_700_000_000.0
    at.session_state["cloud_os_sample"] = {
        "timestamp": 1_700_000_000.0,
        "paused": False,
        "backend": "psutil",
        "per_app_bytes_available": False,
        "system_nic": {
            "download_kbps": 120.5,
            "upload_kbps": 15.0,
            "total_rate_kbps": 135.5,
            "session_recv_bytes": 10_485_760,
            "session_sent_bytes": 1_048_576,
            "session_total_bytes": 11_534_336,
            "session_recv_mb": 10.0,
            "session_sent_mb": 1.0,
            "session_total_mb": 11.0,
            "data_classification": "Measured",
        },
        "applications": [],
        "processes": [{"name": "chrome.exe", "connections": 4}],
    }
    at.session_state["ext_snapshot"] = {
        "timestamp": 1_700_000_000_000,
        "total_bytes": 5_242_880,
        "domains": [{"domain": "example.com", "bytes": 5_242_880, "backgroundBytes": 0, "lastRateKBps": 50.0}],
    }
    at.run()
    assert "Local Companion (OS)" in at.segmented_control[0].options

    # Select Local Companion (OS) and verify Total Data reflects NIC (11.00 MB), NOT NIC + Browser (16.00 MB)
    at.segmented_control[0].set_value("Local Companion (OS)").run()
    assert not at.exception
    total_metric = next(m for m in at.metric if m.label == "Total Data")
    assert total_metric.value == "11.00 MB"

    # Switch back to Extension Snapshot and verify Disconnect revokes cloud OS access
    at.segmented_control[0].set_value("Extension Snapshot").run()
    disc_btn = next(b for b in at.button if b.label == "Disconnect")
    disc_btn.click().run()
    assert not at.exception
    assert at.session_state["cloud_os_connected"] is False
    assert at.session_state["cloud_os_sample"] is None


def test_downloads_setup_page_has_all_four_packages(monkeypatch) -> None:
    monkeypatch.setenv("BI_PUBLIC_MODE", "true")
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    at.switch_page("app_pages/downloads_setup.py").run()
    assert not at.exception
    dl_buttons = at.get("download_button")
    labels = [b.label for b in dl_buttons]
    assert "Download for Chrome" in labels
    assert "Download for Edge" in labels
    assert "Download for Firefox" in labels
    assert "Download Companion (ZIP)" in labels
