"""Bandwidth Inspector — Public Streamlit Dashboard.

Tagline: Know What's Eating Your Internet.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

from agent.memory import MemoryStore
from agent.orchestrator import BandwidthOrchestrator

load_dotenv()

st.set_page_config(
    page_title="Bandwidth Inspector",
    page_icon=":material/network_check:",
    layout="wide",
)


def _detect_public_mode() -> bool:
    if os.getenv("BI_PUBLIC_MODE", "").lower() in ("1", "true", "yes"):
        return True
    try:
        host = (st.context.headers.get("host") or "").lower()
        if host and not (host.startswith("localhost") or host.startswith("127.0.0.1")):
            return True
    except Exception:
        pass
    return False


def init_state() -> None:
    if "session_id" not in st.session_state:
        st.session_state.session_id = uuid.uuid4().hex[:12]
    if "is_public_mode" not in st.session_state:
        st.session_state.is_public_mode = _detect_public_mode()

    if "memory" not in st.session_state:
        if st.session_state.is_public_mode:
            db_path = Path("data/sessions") / st.session_state.session_id / "bandwidth_inspector.db"
            export_dir = Path("exports/sessions") / st.session_state.session_id
        else:
            db_path = Path(os.getenv("BI_DB_PATH", "data/bandwidth_inspector.db"))
            export_dir = Path(os.getenv("BI_EXPORT_DIR", "exports"))
        export_dir.mkdir(parents=True, exist_ok=True)
        st.session_state.export_dir = export_dir
        st.session_state.memory = MemoryStore(db_path)

    if "orchestrator" not in st.session_state:
        st.session_state.orchestrator = BandwidthOrchestrator(st.session_state.memory)
    if "monitoring_state" not in st.session_state:
        st.session_state.monitoring_state = "active"
    if "hotspot_mode" not in st.session_state:
        st.session_state.hotspot_mode = False
    if "auto_investigate" not in st.session_state:
        st.session_state.auto_investigate = False
    if "spike_threshold_kbps" not in st.session_state:
        st.session_state.spike_threshold_kbps = 512
    if "data_limit_mb" not in st.session_state:
        st.session_state.data_limit_mb = 500
    if "ext_snapshot" not in st.session_state:
        st.session_state.ext_snapshot = None
    if "demo_tick" not in st.session_state:
        st.session_state.demo_tick = 1
    if "latest_records" not in st.session_state:
        st.session_state.latest_records = []
    if "latest_classification" not in st.session_state:
        st.session_state.latest_classification = "Unavailable"


init_state()

pages = [
    st.Page("app_pages/welcome.py", title="Welcome / Getting Started", icon=":material/home:", default=True),
    st.Page("app_pages/downloads_setup.py", title="Downloads & Setup", icon=":material/download:"),
    st.Page("app_pages/live_dashboard.py", title="Live Dashboard", icon=":material/speed:"),
    st.Page("app_pages/ai_assistant.py", title="AI Internet Assistant", icon=":material/smart_toy:"),
    st.Page("app_pages/usage_history.py", title="Usage History & Reports", icon=":material/history:"),
    st.Page("app_pages/settings.py", title="Settings", icon=":material/settings:"),
    st.Page("app_pages/developer_tools.py", title="Advanced / Developer Tools", icon=":material/terminal:"),
]

nav = st.navigation(pages)
nav.run()

# Render sidebar status AFTER nav.run() so toggles & settings are always synchronized on the same rerun
with st.sidebar:
    st.markdown("### Bandwidth Inspector")
    st.caption("Know What's Eating Your Internet.")
    st.divider()
    state_label = "Active" if st.session_state.monitoring_state == "active" else "Paused"
    st.markdown(f"**Monitoring:** `{state_label}`")
    st.markdown(f"**Hotspot Mode:** `{'On' if st.session_state.hotspot_mode else 'Off'}`")
    st.markdown(f"**Auto AI Investigate:** `{'On' if st.session_state.auto_investigate else 'Off'}`")
    if st.session_state.is_public_mode:
        st.caption(f"Isolated public session (`{st.session_state.session_id[:6]}`). Local OS controls disabled.")
    else:
        st.caption("Local-first privacy. External AI and IP lookups require explicit consent.")
