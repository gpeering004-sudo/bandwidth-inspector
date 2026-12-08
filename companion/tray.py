"""System Tray Application for Bandwidth Inspector (unprivileged user space).

Provides:
- One-click Open Dashboard (starts Streamlit if not running, opens http://localhost:8501)
- Start / Resume, Pause, Stop monitoring (authenticated against 127.0.0.1:8765)
- Exit
"""

from __future__ import annotations

import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw
import pystray

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from companion.security import load_companion_token

COMPANION_URL = "http://127.0.0.1:8765"
DASHBOARD_URL = "http://localhost:8501"


def _load_tray_icon() -> Image.Image:
    icon_path = ROOT_DIR / "extension" / "icons" / "icon128.png"
    if icon_path.exists():
        return Image.open(icon_path)
    img = Image.new("RGBA", (64, 64), (9, 13, 22, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse([8, 8, 56, 56], outline=(34, 211, 238, 255), width=4)
    draw.polygon([(32, 16), (48, 32), (32, 48), (16, 32)], fill=(124, 58, 237, 255))
    return img


class BandwidthTrayApp:
    """Lightweight Windows system tray controller for Bandwidth Inspector."""

    def __init__(self) -> None:
        self._streamlit_proc: subprocess.Popen[bytes] | None = None
        self._icon: pystray.Icon | None = None

    @staticmethod
    def _headers() -> dict[str, str]:
        tok = load_companion_token()
        return {"X-BI-Token": tok} if tok else {}

    def _is_streamlit_up(self) -> bool:
        try:
            r = httpx.get(f"{DASHBOARD_URL}/_stcore/health", timeout=1.0)
            return r.status_code == 200
        except Exception:
            return False

    def open_dashboard(self, _icon: Any = None, _item: Any = None) -> None:
        if not self._is_streamlit_up():
            if getattr(sys, "frozen", False):
                dash_exe = Path(sys.executable).parent / "BandwidthInspectorDashboard.exe"
                if dash_exe.exists():
                    self._streamlit_proc = subprocess.Popen(
                        [str(dash_exe)],
                        cwd=str(Path(sys.executable).parent),
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
            else:
                app_file = ROOT_DIR / "streamlit_app.py"
                self._streamlit_proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "streamlit",
                        "run",
                        str(app_file),
                        "--server.port",
                        "8501",
                        "--server.headless",
                        "true",
                    ],
                    cwd=str(ROOT_DIR),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        webbrowser.open(DASHBOARD_URL)

    def start_monitoring(self, _icon: Any = None, _item: Any = None) -> None:
        try:
            httpx.post(
                f"{COMPANION_URL}/api/system/control",
                json={"action": "resume"},
                headers=self._headers(),
                timeout=2.0,
            )
        except Exception:
            pass

    def pause_monitoring(self, _icon: Any = None, _item: Any = None) -> None:
        try:
            httpx.post(
                f"{COMPANION_URL}/api/system/control",
                json={"action": "pause"},
                headers=self._headers(),
                timeout=2.0,
            )
        except Exception:
            pass

    def stop_monitoring(self, _icon: Any = None, _item: Any = None) -> None:
        try:
            httpx.post(
                f"{COMPANION_URL}/api/system/control",
                json={"action": "pause"},
                headers=self._headers(),
                timeout=2.0,
            )
            httpx.post(
                f"{COMPANION_URL}/api/system/etw",
                json={"enable": False, "user_consent": False},
                headers=self._headers(),
                timeout=2.0,
            )
        except Exception:
            pass

    def exit_app(self, icon: Any, _item: Any = None) -> None:
        if self._streamlit_proc and self._streamlit_proc.poll() is None:
            self._streamlit_proc.terminate()
        icon.stop()

    def build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem("Open Dashboard", self.open_dashboard, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Start / Resume", self.start_monitoring),
            pystray.MenuItem("Pause", self.pause_monitoring),
            pystray.MenuItem("Stop", self.stop_monitoring),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self.exit_app),
        )

    def run(self) -> None:
        self._icon = pystray.Icon(
            "BandwidthInspector",
            _load_tray_icon(),
            "Bandwidth Inspector — Know What's Eating Your Internet.",
            menu=self.build_menu(),
        )
        self._icon.run()


if __name__ == "__main__":
    BandwidthTrayApp().run()
