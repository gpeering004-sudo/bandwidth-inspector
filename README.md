# Bandwidth Inspector

> **Know What's Eating Your Internet.**  
> Developed by **Soumen Bhowmik**

A lightweight, privacy-first agentic AI network monitor combining a dark-themed public Streamlit dashboard, Chrome/Edge & Firefox Manifest V3 extensions, real MCP client-server integration, SQLite memory, and an optional Windows Local Companion.

---

## Monitoring Modes & Data Classification

Bandwidth Inspector never fabricates bandwidth measurements and clearly distinguishes every value:
- **Measured**: Client-side browser `fetch()` speed/latency tests and (locally) OS-level `psutil` NIC counters.
- **Estimated**: Browser Manifest V3 `webRequest` estimates derived from HTTP `Content-Length` headers, request sizes, and resource-type heuristics.
- **Simulated**: Synthetic traffic generated only when **Interactive Demo (Simulated)** is explicitly selected.
- **Unavailable**: Local OS metrics in public cloud mode, or per-process NIC byte totals without Administrator ETW capture.

---

## Evaluator Quick Start (Streamlit Community Cloud — No Installation Required)

1. Open the deployed Streamlit URL.
2. Start on **Welcome / Getting Started** for an overview of all modes.
3. Try **Live Dashboard → Interactive Demo (Simulated)** and **AI Internet Assistant → Investigate My Internet Usage**.
4. Or install the browser extension from `dist/bandwidth-inspector-extension.zip` (Chrome/Edge) or `dist/bandwidth-inspector-firefox.zip` (Firefox), browse any website, click **Copy Snapshot for Streamlit** in the extension's dashboard, and paste it into **Live Dashboard → Extension Snapshot**.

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
- **Excluded from Git (`.gitignore`):** `.venv/`, `data/`, `exports/`, `backups/`, `.env`, `.streamlit/secrets.toml`, `*.exe`, `build/`, `dist/*.exe`.
- **Cloud Security:** When hosted outside `localhost`/`127.0.0.1` (or with `BI_PUBLIC_MODE=true`), each user session gets an isolated SQLite database and export folder, host `.env` keys are never exposed, and local companion/OS controls are disabled.
