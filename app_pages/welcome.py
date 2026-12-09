"""Welcome & Getting Started page for Bandwidth Inspector."""

from __future__ import annotations

import streamlit as st

st.title("Bandwidth Inspector", icon=":material/network_check:", anchor=False)
st.markdown("### *Know What's Eating Your Internet.*")
st.caption("Developed by **Soumen Bhowmik** • Lightweight, Privacy-First Agentic AI Network Monitor")

env_badge = "Public Cloud Mode (Session-Isolated)" if st.session_state.is_public_mode else "Local Mode (Full Companion Support)"
st.info(
    f"**Environment:** `{env_badge}` — Bandwidth Inspector automatically adapts between local Windows monitoring and public cloud evaluation without exposing API keys, local tokens, or server traffic.",
    title="Environment Status",
)

with st.container(border=True):
    st.subheader("Project Objective & Key Features", anchor=False)
    st.markdown(
        """
**Bandwidth Inspector** helps users and evaluators detect which websites, background browser tabs, and applications are consuming internet bandwidth, understand *why* it is happening, and receive plain-language recommendations—while keeping telemetry local-first and strictly separating **Measured**, **Estimated**, **Simulated**, and **Unavailable** data.

- **Client-Side Speed & Latency Test:** Runs `fetch()` timing directly in your browser (never substituted with server-side host bandwidth).
- **Chrome / Edge / Firefox MV3 Extensions:** Real-time website-wise and tab-wise bandwidth estimation, background tab detection, spike alerts, Hotspot Mode, and CSV export.
- **Autonomous AI Internet Assistant:** Answers *what* is consuming data, *why*, *which* sites use background traffic, and *how* to reduce usage—offline by default, with optional consent-gated **Groq Cloud AI**.
- **Real MCP Integration & SQLite Memory:** Uses official `mcp` stdio servers (`sqlite`, sandboxed `filesystem`, and consent-gated `fetch`) with session-isolated storage.
        """
    )

col_m1, col_m2, col_m3 = st.columns(3)

with col_m1:
    with st.container(border=True, height="stretch"):
        st.subheader("1. Interactive Demo", anchor=False)
        st.caption("Zero installation • Ideal for coaches & evaluators")
        st.markdown(
            """
1. Open **Live Dashboard**.
2. Select **Interactive Demo (Simulated)**.
3. Click **Simulate Next Traffic Tick** to generate traffic spikes and background usage.
4. Open **AI Internet Assistant** and click **Investigate My Internet Usage**.
            """
        )

with col_m2:
    with st.container(border=True, height="stretch"):
        st.subheader("2. Browser Extension & Cloud Sync", anchor=False)
        st.caption("Automatic 5s sync from your own browser")
        st.markdown(
            """
1. Unzip `bandwidth-inspector-extension.zip` (Chrome/Edge) or `bandwidth-inspector-firefox.zip` (Firefox).
2. Load unpacked via `chrome://extensions` (Developer mode) or `about:debugging`.
3. On **Live Dashboard**, click **Generate Token** (masked by default; use **Copy Token** or **Show Token**).
4. In the extension's **Settings**, enable **Cloud Browser Sync**, paste the token, and click **Save Settings** — or use **Copy Snapshot for Streamlit** for manual paste.
            """
        )

with col_m3:
    with st.container(border=True, height="stretch"):
        st.subheader("3. Local Companion (Windows)", anchor=False)
        st.caption("Localhost-only • Optional Cloud Bridge with consent")
        st.markdown(
            """
1. Run the FastAPI Local Companion on `127.0.0.1:8765`:
   `uvicorn companion.telemetry_app:app --host 127.0.0.1 --port 8765`
2. Copy your **Companion Auth Token** (`companion/runtime/companion_token.txt` or local dashboard) into Extension Settings.
3. For **Public Cloud Mode**, opt in to **Include Local Companion OS Telemetry** in Extension Settings to unlock **Local Companion (OS)** via the secure browser bridge (never exposed to the internet, zero double counting).
            """
        )

with st.container(border=True):
    st.subheader("Agentic AI Architecture, Groq & MCP", anchor=False)
    st.markdown(
        """
- **Orchestrator (`agent/orchestrator.py`):** Monitors telemetry → checks SQLite **Trusted Memory** → detects spikes/background traffic with alert deduplication → triggers bounded AI investigation & MCP report persistence.
- **LLM (`agent/llm.py`):** Runs **Offline Rule-Based Analysis** by default. When you explicitly enable **Groq Cloud AI** and grant consent (supplying your own session key in cloud mode), Groq can autonomously invoke `sqlite`, `filesystem`, and `fetch` MCP tools.
- **MCP Servers (`mcp_servers/`):** Real `mcp` SDK stdio servers for SQLite history/alerts, sandboxed report saving, and SSRF-protected URL header checks.
        """
    )

with st.container(border=True):
    st.subheader("Privacy, Security & Monitoring Limitations", anchor=False)
    st.markdown(
        """
- **Data Classification:** Every metric is labeled **Measured** (browser speed test / local OS NIC), **Estimated** (MV3 HTTP header heuristics), **Simulated** (Interactive Demo), or **Unavailable** (local OS metrics in cloud mode, or per-process ETW bytes without Admin).
- **Browser MV3 Limits:** Extensions cannot inspect raw NIC packets or encrypted response bodies.
- **Multi-User Cloud Isolation:** In public cloud mode, each browser session gets an isolated SQLite database and export folder, host `.env` keys are never exposed, pairing tokens are hidden by default with 60m TTL & revocation, and the Local Companion stays strictly on `127.0.0.1:8765` (never exposed to the internet).
        """
    )

c_nav1, c_nav2, c_nav3 = st.columns(3)
with c_nav1:
    st.page_link("app_pages/downloads_setup.py", label="Downloads & Setup", icon=":material/download:", width="stretch")
with c_nav2:
    st.page_link("app_pages/live_dashboard.py", label="Go to Live Dashboard", icon=":material/speed:", width="stretch")
with c_nav3:
    st.page_link("app_pages/ai_assistant.py", label="Open AI Internet Assistant", icon=":material/smart_toy:", width="stretch")
