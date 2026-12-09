# Bandwidth Inspector

> **Know What's Eating Your Internet.**  
> Developed by **Soumen Bhowmik**

A lightweight, privacy-first agentic AI network monitor combining a dark-themed public Streamlit dashboard (`https://bandwidth-inspector-agent.streamlit.app`), Chrome/Edge & Firefox Manifest V3 extensions (`v1.1.0`), real MCP client-server integration, SQLite memory, and an optional Python-based Windows Local Companion.

---

## Monitoring Modes & Data Classification

Bandwidth Inspector never fabricates bandwidth measurements and clearly distinguishes every value:
- **Measured**: Client-side browser `fetch()` speed/latency tests and OS-level `psutil` NIC counters (or optional Windows ETW per-application capture).
- **Estimated**: Browser Manifest V3 `webRequest` estimates derived from HTTP `Content-Length` headers, request sizes, and resource-type heuristics.
- **Simulated**: Synthetic traffic generated only when **Interactive Demo (Simulated)** is explicitly selected.
- **Unavailable**: Local OS metrics when no authenticated companion is connected, or per-process NIC byte totals without Administrator ETW capture.

---

## Quick Start & Downloads

Open the deployed app at **https://bandwidth-inspector-agent.streamlit.app** and visit **Downloads & Setup** in the sidebar:

1. **Interactive Demo (Zero Installation):** Go to **Live Dashboard → Interactive Demo (Simulated)** and click **Simulate Next Traffic Tick**, then run **AI Internet Assistant → Investigate My Internet Usage**.
2. **Browser Extensions (`v1.1.0`):**
   - **Chrome / Edge:** `dist/bandwidth-inspector-extension.zip` (`chrome://extensions` or `edge://extensions` → Developer mode → Load unpacked).
   - **Mozilla Firefox:** `dist/bandwidth-inspector-firefox.zip` (`about:debugging#/runtime/this-firefox` → Load Temporary Add-on → select `manifest.json`; reload after Firefox restarts).
   - **Automatic Cloud Sync:** On **Live Dashboard**, click **Generate Token** (hidden by default; use **Copy Token** / **Show Token**), paste into Extension Settings → **Cloud Browser Sync**, and save.
3. **Python Local Companion (`dist/bandwidth-inspector-local-companion.zip`):**
   - Requires Python 3.10+ on Windows (no EXE, no Windows service, no Admin privileges required).
   - Run `start_companion.bat` (or `uvicorn companion.telemetry_app:app --host 127.0.0.1 --port 8765`).
   - Optionally enable **Include Local Companion OS Telemetry in Cloud Sync** in Extension Settings to unlock **Local Companion (OS)** in Cloud Mode without exposing `127.0.0.1:8765` to the internet or double counting browser + NIC traffic.

---

## Local Development Launch (Python)

```powershell
# 1. Start the Local Companion (port 8765)
.venv\Scripts\python.exe -m uvicorn companion.telemetry_app:app --host 127.0.0.1 --port 8765

# 2. Start the Streamlit Dashboard (port 8501)
.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.port 8501
```

---

## Streamlit Community Cloud Deployment Checklist

- **Main file path:** `streamlit_app.py`
- **Python dependencies:** [requirements.txt](file:///c:/Bandwidth%20Inspector/requirements.txt) (100% Linux-compatible; no Windows-only packages).
- **Tracked Download Packages:** `dist/bandwidth-inspector-extension.zip`, `dist/bandwidth-inspector-firefox.zip`, `dist/bandwidth-inspector-local-companion.zip`.
- **Excluded from Git (`.gitignore`):** `.venv/`, `data/`, `exports/`, `backups/`, `.env`, `.streamlit/secrets.toml`, `*.exe`, `build/`, `dist/*.exe`.
- **Cloud Security:** When hosted outside `localhost`/`127.0.0.1` (or with `BI_PUBLIC_MODE=true`), each user session gets an isolated SQLite database and export folder, host `.env` keys are never exposed, pairing tokens are masked by default with 60-minute TTL & revocation, and the extension cloud bridge is restricted to `https://bandwidth-inspector-agent.streamlit.app/*`.
