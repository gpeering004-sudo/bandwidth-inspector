# Privacy Policy — Bandwidth Inspector

**Bandwidth Inspector** ("Know What's Eating Your Internet.") is a local-first, privacy-first network inspection tool.

## 1. Data Collection & Local Storage
- **Chrome/Edge MV3 Extension:** All website and tab bandwidth estimates, alerts, trusted domains, and settings are stored locally in `chrome.storage.local`. Nothing is sent to any cloud server.
- **Public Streamlit Dashboard:** Runs client-side speed/latency tests directly in your browser. It does not collect or store your personal browsing history on any remote server unless you explicitly paste a snapshot during your active session.
- **Windows Local Companion:** Stores usage history, trusted entities, and agent activity logs locally in `data/bandwidth_inspector.db` (SQLite).

## 2. Explicit Consent Gates
- **External AI (Groq API):** Disabled by default. Only invoked when you explicitly enable Groq, provide an API key, and check the consent box.
- **External DNS/IP Lookup & Fetch MCP:** Disabled by default. Requires explicit user consent per lookup.

## 3. User Control & Data Retention
- You can pause, resume, or reset monitoring at any time.
- You can configure automatic history retention (days) and permanently delete all local history with one click.
- Closing browser tabs or terminating local processes always requires explicit user confirmation, and critical Windows system processes are strictly protected.
