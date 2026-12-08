"""Headless Streamlit AppTest verification for all 6 pages in both Local and Public Cloud modes."""

from __future__ import annotations

from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "streamlit_app.py")

ALL_PAGES = (
    "app_pages/welcome.py",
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
