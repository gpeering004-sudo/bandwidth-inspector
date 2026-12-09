# Privacy Policy — Bandwidth Inspector

**Bandwidth Inspector** ("Know What's Eating Your Internet.") is a local-first, privacy-first network inspection tool.

## 1. Data Collection & Local Storage
- **Chrome / Edge / Firefox MV3 Extensions:** Website and tab bandwidth estimates, alerts, trusted domains, and settings are stored locally in browser `storage.local`. Nothing leaves your browser unless you explicitly enable Cloud Browser Sync or Local Companion Sync.
- **Cloud Browser Bridge (`https://bandwidth-inspector-agent.streamlit.app/*`):** Restricted exclusively to the exact production origin. Synchronization requires an explicit, session-isolated pairing token (hidden by default, 60-minute TTL, revocable via **Disconnect**).
- **Public Streamlit Dashboard:** Runs client-side speed/latency tests directly in your browser. Each visitor session uses an isolated temporary SQLite database and export folder. Host `.env` keys are never exposed.
- **Python Local Companion (`127.0.0.1:8765`):** Binds strictly to localhost and requires `X-BI-Token` authentication (`companion/runtime/companion_token.txt`). It is never exposed directly to the internet.

## 2. Explicit Consent Gates
- **Local Companion OS Telemetry in Cloud Sync:** Disabled by default (`cloudShareOsTelemetry: false`). When explicitly enabled by the user, only minimized OS NIC rates, session byte counters, ETW app summaries (if active), and `{ name, connections }` entries are relayed through the paired extension bridge — never PIDs, command lines, usernames, or local file paths. Disabling consent or clicking **Disconnect** immediately stops sharing and clears session OS state.
- **External AI (Groq API):** Disabled by default. Only invoked when you explicitly enable Groq, provide an API key, and check the consent box.
- **External DNS/IP Lookup & Fetch MCP:** Disabled by default. Requires explicit user consent per lookup.

## 3. User Control & Data Retention
- You can pause, resume, reset monitoring, or revoke pairing tokens at any time.
- You can configure automatic history retention (days) and permanently delete all local history with one click.
- Browser and OS NIC traffic are never summed together (no double counting), and Bandwidth Inspector does not expose process termination controls.
