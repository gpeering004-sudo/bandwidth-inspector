"""Downloads & Setup page for Bandwidth Inspector."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

DIST_DIR = Path(__file__).resolve().parent.parent / "dist"
CHROME_EDGE_ZIP = DIST_DIR / "bandwidth-inspector-extension.zip"
FIREFOX_ZIP = DIST_DIR / "bandwidth-inspector-firefox.zip"
COMPANION_ZIP = DIST_DIR / "bandwidth-inspector-local-companion.zip"

EXT_VERSION = "1.1.0"
RELEASE_DATE = "2026-12-09"


def _read_zip(path: Path) -> bytes | None:
    if path.is_file():
        return path.read_bytes()
    return None


def _fmt_kb(data: bytes | None) -> str:
    if not data:
        return "Unavailable"
    return f"{len(data) / 1024:.1f} KB"


st.title("Downloads & Setup", icon=":material/download:", anchor=False)
st.caption(
    f"Official Packages • Version `v{EXT_VERSION}` • Released `{RELEASE_DATE}` • "
    "Privacy-first, zero-telemetry-leakage browser extensions & Python Local Companion"
)

chrome_bytes = _read_zip(CHROME_EDGE_ZIP)
firefox_bytes = _read_zip(FIREFOX_ZIP)
companion_bytes = _read_zip(COMPANION_ZIP)

with st.container(border=True):
    st.subheader("Download Official Packages", anchor=False)
    c1, c2, c3, c4 = st.columns(4)

    with c1:
        with st.container(border=True, height="stretch"):
            st.markdown("### Google Chrome")
            st.caption(f"MV3 v{EXT_VERSION} • {_fmt_kb(chrome_bytes)} • {RELEASE_DATE}")
            st.write("Real-time tab & website bandwidth estimates + Cloud Bridge.")
            if chrome_bytes:
                st.download_button(
                    "Download for Chrome",
                    data=chrome_bytes,
                    file_name="bandwidth-inspector-extension.zip",
                    mime="application/zip",
                    type="primary",
                    icon=":material/download:",
                    key="dl_chrome_ext",
                    width="stretch",
                )
            else:
                st.warning("Chrome package missing.")

    with c2:
        with st.container(border=True, height="stretch"):
            st.markdown("### Microsoft Edge")
            st.caption(f"MV3 v{EXT_VERSION} • {_fmt_kb(chrome_bytes)} • {RELEASE_DATE}")
            st.write("Chromium MV3 compatible with Microsoft Edge (Desktop).")
            if chrome_bytes:
                st.download_button(
                    "Download for Edge",
                    data=chrome_bytes,
                    file_name="bandwidth-inspector-edge-extension.zip",
                    mime="application/zip",
                    type="primary",
                    icon=":material/download:",
                    key="dl_edge_ext",
                    width="stretch",
                )
            else:
                st.warning("Edge package missing.")

    with c3:
        with st.container(border=True, height="stretch"):
            st.markdown("### Mozilla Firefox")
            st.caption(f"MV3 v{EXT_VERSION} • {_fmt_kb(firefox_bytes)} • {RELEASE_DATE}")
            st.write("Firefox 109+ MV3 extension with Cloud & Companion Bridge.")
            if firefox_bytes:
                st.download_button(
                    "Download for Firefox",
                    data=firefox_bytes,
                    file_name="bandwidth-inspector-firefox.zip",
                    mime="application/zip",
                    type="primary",
                    icon=":material/download:",
                    key="dl_firefox_ext",
                    width="stretch",
                )
            else:
                st.warning("Firefox package missing.")

    with c4:
        with st.container(border=True, height="stretch"):
            st.markdown("### Windows Companion")
            st.caption(f"Python v{EXT_VERSION} • {_fmt_kb(companion_bytes)} • {RELEASE_DATE}")
            st.write("Lightweight localhost (`127.0.0.1:8765`) NIC & process monitor.")
            if companion_bytes:
                st.download_button(
                    "Download Companion (ZIP)",
                    data=companion_bytes,
                    file_name="bandwidth-inspector-local-companion.zip",
                    mime="application/zip",
                    icon=":material/download:",
                    key="dl_local_companion",
                    width="stretch",
                )
            else:
                st.warning("Companion package missing.")

with st.container(border=True):
    st.subheader("Browser Installation Instructions", anchor=False)
    tab_chrome, tab_edge, tab_ff = st.tabs(["Google Chrome", "Microsoft Edge", "Mozilla Firefox"])

    with tab_chrome:
        st.markdown(
            """
1. Click **Download for Chrome** above and extract `bandwidth-inspector-extension.zip` to a permanent folder.
2. Open `chrome://extensions` in the Chrome address bar.
3. Enable **Developer mode** (toggle in the top-right corner).
4. Click **Load unpacked** and select the extracted folder (containing `manifest.json`).
5. Click the puzzle-piece **Extensions** icon in the toolbar and **Pin** **Bandwidth Inspector**.
            """
        )

    with tab_edge:
        st.markdown(
            """
1. Click **Download for Edge** above and extract the ZIP to a permanent folder.
2. Open `edge://extensions` in Microsoft Edge.
3. Enable **Developer mode** (toggle on the left sidebar).
4. Click **Load unpacked** and select the extracted folder (containing `manifest.json`).
5. Pin **Bandwidth Inspector** to the Edge toolbar from the Extensions menu.
            """
        )

    with tab_ff:
        st.markdown(
            """
1. Click **Download for Firefox** above and extract `bandwidth-inspector-firefox.zip` to a folder.
2. Open `about:debugging#/runtime/this-firefox` in Mozilla Firefox.
3. Click **Load Temporary Add-on...**.
4. Select `manifest.json` inside the extracted folder.
5. Pin **Bandwidth Inspector** from the Firefox Extensions puzzle icon.
            """
        )
        st.warning(
            "**Firefox Temporary Add-on Limitation:** Temporary extensions loaded via `about:debugging` are automatically unloaded "
            "whenever Firefox restarts. After restarting Firefox, simply reopen `about:debugging#/runtime/this-firefox` and select "
            "`manifest.json` again (takes ~5 seconds).",
            title="Important Note for Mozilla Firefox Users",
        )

col_s1, col_s2 = st.columns(2)

with col_s1:
    with st.container(border=True, height="stretch"):
        st.subheader("Cloud Sync & Pairing Tokens", anchor=False)
        st.markdown(
            """
1. Open **Live Dashboard** → **Extension Snapshot**.
2. Click **Generate Token** (valid for 60 minutes; masked by default for screen-sharing privacy).
3. Click **Copy Token** (or **Show Token** to inspect).
4. Open the extension popup → **Standalone Live Dashboard** → **Settings**.
5. Check **Cloud Browser Sync (Streamlit Community Cloud)**, paste the token into **Cloud Pairing Token**, and click **Save Settings**.
6. Browse any website — **Extension Detected**, **Token Validated**, **Snapshot Received**, and **Last Successful Sync** update automatically every 5 seconds.
            """
        )

with col_s2:
    with st.container(border=True, height="stretch"):
        st.subheader("Python Local Companion Setup (Windows)", anchor=False)
        st.markdown(
            """
1. Requires **Python 3.10+** (no EXE, no Windows service, and no Administrator privileges needed).
2. Extract `bandwidth-inspector-local-companion.zip` and double-click `start_companion.bat` (or run `uvicorn companion.telemetry_app:app --host 127.0.0.1 --port 8765`).
3. On startup, the companion generates an auth token at `companion/runtime/companion_token.txt`.
4. In Extension **Settings**, enable **Sync to Local Windows Companion**, paste the **Companion Auth Token**, and optionally check **Include Local Companion OS Telemetry in Cloud Sync** (explicit consent).
5. Click **Save Settings** — **Local Companion (OS)** unlocks in the dashboard with **No Double Counting** protection.
            """
        )

with st.container(border=True):
    st.subheader("Interactive Demo (Zero Installation for Evaluators & Coaches)", anchor=False)
    st.markdown(
        """
Want to evaluate Bandwidth Inspector immediately without installing any browser extension or Python package?
1. Open **Live Dashboard** and select **Interactive Demo (Simulated)**.
2. Click **Simulate Next Traffic Tick** to generate simulated traffic spikes and background tab usage.
3. Open **AI Internet Assistant** and click **Investigate My Internet Usage** to see autonomous anomaly detection, SQLite trusted memory, and real MCP tool execution in action.
        """
    )

c_b1, c_b2 = st.columns(2)
with c_b1:
    st.page_link("app_pages/live_dashboard.py", label="Open Live Dashboard", icon=":material/speed:", width="stretch")
with c_b2:
    st.page_link("app_pages/welcome.py", label="Back to Welcome / Getting Started", icon=":material/home:", width="stretch")
