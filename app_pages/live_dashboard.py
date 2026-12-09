"""Live Dashboard & Client-Side Speed Test page for Bandwidth Inspector."""

from __future__ import annotations

import datetime as dt
import json
import random
import secrets
import time
from typing import Any

import httpx
import pandas as pd
import streamlit as st

from agent.llm import explain_with_agent
from agent.tools import generate_usage_report
from companion.security import load_companion_token

COMPANION_URL = "http://127.0.0.1:8765"
CLOUD_PAIR_TTL_SEC = 3600

_CLOUD_BRIDGE_JS = """
export default function(component) {
    const { data, setTriggerValue } = component;
    const expectedToken = data && data.token ? data.token : "";
    const expiresAt = data && data.expires_at ? data.expires_at : 0;
    let helloReported = false;

    const reportHello = () => {
        if (!helloReported) {
            helloReported = true;
            setTriggerValue("hello", Date.now());
        }
    };

    const sendAck = (status, error = "") => {
        window.postMessage({ type: "BI_CLOUD_ACK", status, error }, window.location.origin);
    };

    const onMessage = (event) => {
        if (event.source !== window || event.origin !== window.location.origin || !event.data) return;
        if (event.data.type === "BI_EXTENSION_HELLO") {
            reportHello();
            return;
        }
        if (event.data.type !== "BI_CLOUD_SNAPSHOT") return;
        reportHello();
        if (!expectedToken) {
            sendAck("no_token", "No active pairing token in dashboard. Click Generate Token.");
            setTriggerValue("diag", { status: "no_token", ts: Date.now() });
            return;
        }
        if ((Date.now() / 1000) > expiresAt) {
            sendAck("expired", "Pairing token expired. Click Regenerate Token.");
            setTriggerValue("diag", { status: "expired", ts: Date.now() });
            return;
        }
        if (event.data.token !== expectedToken) {
            sendAck("token_mismatch", "Token mismatch. Copy the current token from the dashboard.");
            setTriggerValue("diag", { status: "token_mismatch", ts: Date.now() });
            return;
        }
        sendAck("synced", "");
        setTriggerValue("snapshot", { token: event.data.token, payload: event.data.payload });
    };

    window.addEventListener("message", onMessage);
    window.postMessage({ type: "BI_BRIDGE_READY" }, window.location.origin);
    return () => window.removeEventListener("message", onMessage);
}
"""

_COPY_BTN_JS = """
export default function(component) {
    const { data, parentElement } = component;
    const tok = (data && data.token) ? data.token : "";
    const label = (data && data.label) ? data.label : "Copy Token";
    parentElement.innerHTML = `<button type="button" style="width:100%;padding:0.42rem 0.75rem;border-radius:0.5rem;border:1px solid rgba(250,250,250,0.2);background:#1e293b;color:#f8fafc;cursor:pointer;font-size:0.875rem;">${label}</button>`;
    const btn = parentElement.querySelector("button");
    btn.onclick = async () => {
        if (!tok) return;
        try {
            await navigator.clipboard.writeText(tok);
            btn.textContent = "Copied!";
            setTimeout(() => { btn.textContent = label; }, 1500);
        } catch {
            btn.textContent = "Copy failed";
        }
    };
}
"""

_cloud_bridge_component = st.components.v2.component(
    "bi_cloud_extension_bridge",
    js=_CLOUD_BRIDGE_JS,
)

_copy_token_component = st.components.v2.component(
    "bi_copy_token_btn",
    js=_COPY_BTN_JS,
)


def _companion_headers() -> dict[str, str]:
    if st.session_state.is_public_mode:
        return {}
    tok = load_companion_token()
    return {"X-BI-Token": tok} if tok else {}

st.title("Bandwidth Inspector", icon=":material/speed:", anchor=False)
st.caption("Know What's Eating Your Internet. • Privacy-first browser & local network intelligence")

source_options = ["Extension Snapshot", "Interactive Demo (Simulated)"]
if not st.session_state.is_public_mode or st.session_state.get("cloud_os_connected"):
    source_options.append("Local Companion (OS)")

# Controls bar
with st.container(border=True):
    ctrl_cols = st.columns([2.2, 0.9, 0.9, 1.1, 1.2, 1.3], vertical_alignment="bottom")
    with ctrl_cols[0]:
        data_source = st.segmented_control(
            "Telemetry source",
            source_options,
            default="Extension Snapshot",
            key="data_source_mode",
        )
    with ctrl_cols[1]:
        if st.session_state.monitoring_state == "active":
            if st.button("Pause", icon=":material/pause:", width="stretch"):
                st.session_state.monitoring_state = "paused"
                if not st.session_state.is_public_mode:
                    try:
                        httpx.post(f"{COMPANION_URL}/api/system/control", json={"action": "pause"}, headers=_companion_headers(), timeout=1.0)
                    except Exception:
                        pass
                st.rerun()
        else:
            if st.button("Resume", icon=":material/play_arrow:", type="primary", width="stretch"):
                st.session_state.monitoring_state = "active"
                if not st.session_state.is_public_mode:
                    try:
                        httpx.post(f"{COMPANION_URL}/api/system/control", json={"action": "resume"}, headers=_companion_headers(), timeout=1.0)
                    except Exception:
                        pass
                st.rerun()
    with ctrl_cols[2]:
        if st.button("Reset", icon=":material/restart_alt:", width="stretch"):
            st.session_state.ext_snapshot = None
            st.session_state.manual_snapshot_active = False
            st.session_state.last_sync_key = None
            st.session_state.last_analysis = None
            st.session_state.os_sample = None
            st.session_state.demo_tick = 1
            if not st.session_state.is_public_mode:
                try:
                    httpx.post(f"{COMPANION_URL}/api/system/control", json={"action": "reset"}, headers=_companion_headers(), timeout=1.0)
                except Exception:
                    pass
            st.rerun()
    with ctrl_cols[3]:
        st.session_state.hotspot_mode = st.toggle(
            "Hotspot Mode",
            value=st.session_state.hotspot_mode,
            help="Reduces spike and data-limit thresholds by 60% for metered connections.",
        )
    with ctrl_cols[4]:
        st.session_state.auto_investigate = st.toggle(
            "Auto AI Investigate",
            value=st.session_state.auto_investigate,
            help="Automatically runs offline rule-based investigation & MCP alert/report logging when anomalies occur.",
        )
    with ctrl_cols[5]:
        with st.popover("Thresholds & Limits", icon=":material/tune:"):
            st.session_state.spike_threshold_kbps = st.slider(
                "Spike threshold (KB/s)",
                min_value=64,
                max_value=5000,
                value=st.session_state.spike_threshold_kbps,
                step=64,
            )
            st.session_state.data_limit_mb = st.slider(
                "Session data limit (MB)",
                min_value=50,
                max_value=5000,
                value=st.session_state.data_limit_mb,
                step=50,
            )

# Client-side browser speed & latency test
with st.container(border=True):
    st.subheader("Client-Side Internet Speed & Latency Test", anchor=False)
    st.caption(
        "Runs directly in your browser using `fetch()` timing — **Measured (Client Browser)**, "
        "never substituted with server-side host bandwidth."
    )
    st.html(
        """
        <div style="font-family: system-ui, sans-serif; color: #f1f5f9; display: flex; flex-wrap: wrap; gap: 14px; align-items: center;">
          <button id="bi-speed-btn" style="background:#7c3aed; color:#fff; border:none; border-radius:8px; padding:9px 16px; font-weight:600; cursor:pointer;">
            Run Browser Speed &amp; Latency Test
          </button>
          <div style="background:#111827; border:1px solid #1f2937; border-radius:8px; padding:8px 14px;">
            <span style="color:#94a3b8; font-size:12px;">Latency (RTT):</span>
            <strong id="bi-rtt" style="margin-left:6px; color:#22d3ee;">—</strong>
          </div>
          <div style="background:#111827; border:1px solid #1f2937; border-radius:8px; padding:8px 14px;">
            <span style="color:#94a3b8; font-size:12px;">Est. Download:</span>
            <strong id="bi-dl" style="margin-left:6px; color:#34d399;">—</strong>
          </div>
          <span id="bi-speed-status" style="font-size:12px; color:#94a3b8;">Ready</span>
        </div>
        <script>
        (function() {
          const btn = document.getElementById("bi-speed-btn");
          const rttEl = document.getElementById("bi-rtt");
          const dlEl = document.getElementById("bi-dl");
          const statusEl = document.getElementById("bi-speed-status");
          if (!btn) return;
          btn.addEventListener("click", async () => {
            btn.disabled = true;
            statusEl.textContent = "Measuring browser RTT...";
            try {
              const pings = [];
              for (let i = 0; i < 3; i++) {
                const t0 = performance.now();
                await fetch("https://speed.cloudflare.com/__down?bytes=0", { cache: "no-store", mode: "cors" });
                pings.push(performance.now() - t0);
              }
              const avgRtt = pings.reduce((a, b) => a + b, 0) / pings.length;
              rttEl.textContent = avgRtt.toFixed(1) + " ms";

              statusEl.textContent = "Measuring download throughput (5 MB)...";
              const testBytes = 5 * 1024 * 1024;
              const d0 = performance.now();
              const resp = await fetch("https://speed.cloudflare.com/__down?bytes=" + testBytes, { cache: "no-store", mode: "cors" });
              const buf = await resp.arrayBuffer();
              const sec = Math.max((performance.now() - d0) / 1000, 0.05);
              const mbps = ((buf.byteLength * 8) / (sec * 1e6));
              dlEl.textContent = mbps.toFixed(2) + " Mbps";
              statusEl.textContent = "Completed (Measured in your browser)";
            } catch (err) {
              statusEl.textContent = "External speed endpoint blocked/offline (" + err.message + ")";
            } finally {
              btn.disabled = false;
            }
          });
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def build_demo_items(tick: int) -> list[dict[str, Any]]:
    rng = random.Random(42 + tick)
    return [
        {
            "entity": "youtube.com",
            "entity_type": "website",
            "bytes_total": int((38 + tick * 6 + rng.randint(1, 8)) * 1024 * 1024),
            "bytes_background": int(4 * 1024 * 1024),
            "rate_kbps": round(820 + rng.uniform(0, 350), 1),
            "data_classification": "Simulated",
        },
        {
            "entity": "github.com",
            "entity_type": "website",
            "bytes_total": int((6 + rng.randint(1, 3)) * 1024 * 1024),
            "bytes_background": int(1.2 * 1024 * 1024),
            "rate_kbps": round(95 + rng.uniform(0, 40), 1),
            "data_classification": "Simulated",
        },
        {
            "entity": "meet.google.com",
            "entity_type": "website",
            "bytes_total": int((24 + tick * 3) * 1024 * 1024),
            "bytes_background": int(14 * 1024 * 1024),
            "rate_kbps": round(480 + rng.uniform(0, 120), 1),
            "data_classification": "Simulated",
        },
        {
            "entity": "cdn.jsdelivr.net",
            "entity_type": "website",
            "bytes_total": int(3.4 * 1024 * 1024),
            "bytes_background": int(2.9 * 1024 * 1024),
            "rate_kbps": round(42 + rng.uniform(0, 20), 1),
            "data_classification": "Simulated",
        },
    ]


@st.fragment(run_every=5)
def render_live_telemetry(selected_source: str) -> None:
    records: list[dict[str, Any]] = []
    classification_label = "Estimated (Browser MV3)"
    is_active = st.session_state.monitoring_state == "active"

    # Always run Cloud Browser Bridge in Public Cloud Mode so both Extension Snapshot
    # and Cloud-bridged Local Companion (OS) receive 5s updates & server-side token validation.
    if st.session_state.is_public_mode:
        now_ts = time.time()
        tok = st.session_state.get("cloud_pair_token")
        exp = st.session_state.get("cloud_pair_expires_at", 0.0)
        if tok and now_ts > exp:
            st.session_state.cloud_pair_token = None
            st.session_state.cloud_pair_expires_at = 0.0
            st.session_state.cloud_token_validated = "Expired"
            st.session_state.cloud_os_connected = False
            st.session_state.cloud_os_sample = None
            st.session_state.cloud_os_status = "disabled"
            st.session_state.cloud_os_error = ""
            tok = None

        bridge_res = _cloud_bridge_component(
            data={"token": tok or "", "expires_at": exp},
            on_hello_change=lambda: None,
            on_diag_change=lambda: None,
            on_snapshot_change=lambda: None,
            key="bi_cloud_bridge",
        )
        if getattr(bridge_res, "hello", None):
            st.session_state.cloud_ext_detected = True

        diag = getattr(bridge_res, "diag", None)
        if isinstance(diag, dict):
            st.session_state.cloud_ext_detected = True
            d_stat = diag.get("status")
            if d_stat == "token_mismatch":
                st.session_state.cloud_token_validated = "Mismatch"
            elif d_stat == "expired":
                st.session_state.cloud_token_validated = "Expired"
            elif d_stat == "no_token":
                st.session_state.cloud_token_validated = "No Token"

        raw_incoming = getattr(bridge_res, "snapshot", None)
        if isinstance(raw_incoming, dict) and "payload" in raw_incoming:
            recv_tok = raw_incoming.get("token")
            incoming = raw_incoming.get("payload")
            token_ok = bool(tok and now_ts <= exp and recv_tok == tok)
        else:
            incoming = raw_incoming
            token_ok = bool(tok and now_ts <= exp)

        if token_ok and isinstance(incoming, dict) and "domains" in incoming:
            st.session_state.cloud_ext_detected = True
            st.session_state.cloud_token_validated = "Validated"
            st.session_state.cloud_snapshot_received = True
            if not st.session_state.get("manual_snapshot_active"):
                st.session_state.ext_snapshot = incoming
                st.session_state.cloud_pair_last_sync = now_ts

            prev_os_connected = bool(st.session_state.get("cloud_os_connected"))
            if incoming.get("os_telemetry_enabled"):
                os_stat = str(incoming.get("os_telemetry_status") or "unknown")
                os_err = str(incoming.get("os_telemetry_error") or "")
                os_payload = incoming.get("os_telemetry")
                st.session_state.cloud_os_status = os_stat
                st.session_state.cloud_os_error = os_err
                if isinstance(os_payload, dict) and "system_nic" in os_payload:
                    st.session_state.cloud_os_sample = os_payload
                    st.session_state.cloud_os_connected = True
                    st.session_state.cloud_os_last_sync = now_ts
                    if not prev_os_connected:
                        st.rerun()
                else:
                    st.session_state.cloud_os_connected = False
                    if os_stat in ("auth_failed", "offline", "no_token", "error"):
                        st.session_state.cloud_os_sample = None
            else:
                st.session_state.cloud_os_status = "disabled"
                st.session_state.cloud_os_error = ""
                st.session_state.cloud_os_connected = False
                st.session_state.cloud_os_sample = None

    if selected_source == "Extension Snapshot":
        classification_label = "Estimated (Browser MV3)"
        sync_status_msg = ""
        last_sync_str = "Never"
        stale_warning = None

        if st.session_state.is_public_mode:
            tok = st.session_state.get("cloud_pair_token")
            last_cloud_sync = st.session_state.get("cloud_pair_last_sync")
            if tok and last_cloud_sync:
                sync_status_msg = "Cloud Browser Bridge Connected (Auto-syncing from your paired browser extension)"
                last_sync_str = dt.datetime.fromtimestamp(last_cloud_sync).strftime("%Y-%m-%d %H:%M:%S")
            elif tok:
                sync_status_msg = "Cloud Pairing Token Active — paste this token in your extension's Cloud Sync settings to start live sync."
            else:
                sync_status_msg = "Public Cloud Mode — generate a session pairing token below or paste a snapshot manually."
        elif st.session_state.get("manual_snapshot_active"):
            sync_status_msg = "Manual Snapshot Mode — displaying pasted browser snapshot (auto-sync paused until resumed)."
            snap_ts = (st.session_state.ext_snapshot or {}).get("timestamp", 0)
            if snap_ts:
                last_sync_str = dt.datetime.fromtimestamp(snap_ts / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
        elif is_active:
            try:
                r = httpx.get(f"{COMPANION_URL}/api/extension/latest", headers=_companion_headers(), timeout=1.2)
                data = r.json()
                if "domains" in data:
                    st.session_state.ext_snapshot = data
                    sync_status_msg = "Connected (Auto-syncing every 5s via Local Companion)"
                    recv_ts = data.get("received_at") or (data.get("timestamp", 0) / 1000.0)
                    if recv_ts:
                        last_sync_str = dt.datetime.fromtimestamp(recv_ts).strftime("%Y-%m-%d %H:%M:%S")
                    if data.get("stale"):
                        stale_warning = (
                            f"Stale telemetry warning: last extension update was {data.get('age_seconds', 0):.0f}s ago. "
                            "Browse a webpage or confirm the extension is Active."
                        )
                else:
                    sync_status_msg = "Companion Connected — waiting for first extension snapshot (browse any tab)."
            except Exception:
                sync_status_msg = "Companion Offline (127.0.0.1:8765) — automatic sync unavailable; use manual paste below."
        else:
            sync_status_msg = "Monitoring Paused — live auto-sync paused."

        with st.container(border=True):
            s_c1, s_c2 = st.columns([3, 1])
            with s_c1:
                st.markdown(f"**Sync Status:** {sync_status_msg}")
            with s_c2:
                st.markdown(f"**Last Sync:** `{last_sync_str}`")
                if st.session_state.get("manual_snapshot_active") and not st.session_state.is_public_mode:
                    if st.button("Resume Auto-Sync", width="stretch"):
                        st.session_state.manual_snapshot_active = False
                        st.session_state.last_sync_key = None
                        st.rerun()
            if st.session_state.is_public_mode:
                c_p1, c_p2, c_p3 = st.columns(3)
                tok = st.session_state.get("cloud_pair_token")
                with c_p1:
                    if not tok:
                        if st.button("Generate Token", type="primary", icon=":material/key:", width="stretch"):
                            st.session_state.cloud_pair_token = secrets.token_urlsafe(24)
                            st.session_state.cloud_pair_expires_at = time.time() + CLOUD_PAIR_TTL_SEC
                            st.session_state.cloud_pair_last_sync = None
                            st.session_state.cloud_token_validated = "Pending"
                            st.session_state.cloud_snapshot_received = False
                            st.session_state.show_cloud_token = False
                            st.session_state.cloud_os_connected = False
                            st.session_state.cloud_os_sample = None
                            st.rerun()
                    else:
                        if st.button("Regenerate Token", icon=":material/refresh:", width="stretch"):
                            st.session_state.cloud_pair_token = secrets.token_urlsafe(24)
                            st.session_state.cloud_pair_expires_at = time.time() + CLOUD_PAIR_TTL_SEC
                            st.session_state.cloud_pair_last_sync = None
                            st.session_state.cloud_token_validated = "Pending"
                            st.session_state.cloud_snapshot_received = False
                            st.session_state.show_cloud_token = False
                            st.session_state.cloud_os_connected = False
                            st.session_state.cloud_os_sample = None
                            st.rerun()
                with c_p2:
                    if tok:
                        if st.button("Disconnect", icon=":material/link_off:", width="stretch"):
                            st.session_state.cloud_pair_token = None
                            st.session_state.cloud_pair_expires_at = 0.0
                            st.session_state.cloud_pair_last_sync = None
                            st.session_state.cloud_token_validated = "No Token"
                            st.session_state.cloud_snapshot_received = False
                            st.session_state.show_cloud_token = False
                            st.session_state.cloud_os_connected = False
                            st.session_state.cloud_os_sample = None
                            st.session_state.cloud_os_last_sync = None
                            st.session_state.cloud_os_status = "disabled"
                            st.session_state.cloud_os_error = ""
                            st.rerun()
                with c_p3:
                    if tok:
                        exp_str = dt.datetime.fromtimestamp(st.session_state.cloud_pair_expires_at).strftime("%H:%M:%S")
                        st.caption(f"Token expires at `{exp_str}` (60m TTL)")

                d_c1, d_c2, d_c3, d_c4 = st.columns(4)
                ext_det = "Yes" if st.session_state.get("cloud_ext_detected") else "Waiting..."
                tok_val = st.session_state.get("cloud_token_validated") or ("Pending" if tok else "No Token")
                snap_rec = "Yes" if st.session_state.get("cloud_snapshot_received") else "No"
                last_ok = (
                    dt.datetime.fromtimestamp(st.session_state.cloud_pair_last_sync).strftime("%H:%M:%S")
                    if st.session_state.get("cloud_pair_last_sync")
                    else "Never"
                )
                d_c1.caption(f"**Extension Detected:** `{ext_det}`")
                d_c2.caption(f"**Token Validated:** `{tok_val}`")
                d_c3.caption(f"**Snapshot Received:** `{snap_rec}`")
                d_c4.caption(f"**Last Successful Sync:** `{last_ok}`")

                os_stat = st.session_state.get("cloud_os_status", "disabled")
                os_last = st.session_state.get("cloud_os_last_sync")
                os_err = st.session_state.get("cloud_os_error", "")
                if os_stat == "connected" and os_last:
                    os_last_str = dt.datetime.fromtimestamp(os_last).strftime("%H:%M:%S")
                    st.caption(f"**Local Companion (OS via Bridge):** `Connected` (Last Sync: `{os_last_str}`) — `Local Companion (OS)` mode unlocked above.")
                elif os_stat in ("auth_failed", "offline", "no_token", "error") and os_err:
                    st.caption(f"**Local Companion (OS via Bridge):** `{os_stat}` — {os_err}")
                else:
                    st.caption("**Local Companion (OS via Bridge):** `Disabled` (enable *Include Local Companion OS Telemetry* in Extension Settings with explicit consent).")

                if tok:
                    show_tok = bool(st.session_state.get("show_cloud_token", False))
                    st.caption("Session pairing token (hidden by default; copy or reveal below and paste into your extension's **Cloud Browser Sync** settings):")
                    t_c1, t_c2, t_c3 = st.columns([2.4, 0.8, 0.8], vertical_alignment="center")
                    with t_c1:
                        st.code(tok if show_tok else ("•" * len(tok)), language="text")
                    with t_c2:
                        if st.button("Hide Token" if show_tok else "Show Token", key="toggle_show_cloud_tok", width="stretch"):
                            st.session_state.show_cloud_token = not show_tok
                            st.rerun()
                    with t_c3:
                        _copy_token_component(data={"token": tok, "label": "Copy Token"}, key="copy_cloud_tok_btn")
            else:
                tok = load_companion_token()
                if tok:
                    with st.popover("Extension Pairing Token", icon=":material/key:"):
                        show_comp_tok = bool(st.session_state.get("show_companion_token", False))
                        st.caption("Paste this token into your browser extension's Settings -> Companion Auth Token to enable authenticated 5s sync:")
                        st.code(tok if show_comp_tok else ("•" * len(tok)), language="text")
                        tc1, tc2 = st.columns(2)
                        with tc1:
                            if st.button("Hide Token" if show_comp_tok else "Show Token", key="toggle_show_comp_tok", width="stretch"):
                                st.session_state.show_companion_token = not show_comp_tok
                                st.rerun()
                        with tc2:
                            _copy_token_component(data={"token": tok, "label": "Copy Token"}, key="copy_comp_tok_btn")
            if stale_warning:
                st.warning(stale_warning)

        with st.expander("Manual Fallback: Paste Chrome/Edge/Firefox Extension Snapshot", expanded=st.session_state.ext_snapshot is None):
            col_a, col_b = st.columns([3, 1], vertical_alignment="bottom")
            with col_a:
                pasted = st.text_area(
                    "Paste JSON from extension 'Copy Snapshot for Streamlit'",
                    height=100,
                    placeholder='{"source":"chrome_mv3_extension","domains":[...]}',
                    key="manual_snapshot_paste",
                )
            with col_b:
                if st.button("Load Pasted Snapshot", type="primary", width="stretch"):
                    try:
                        parsed = json.loads(pasted)
                        if not isinstance(parsed, dict) or "domains" not in parsed or not isinstance(parsed["domains"], list):
                            raise ValueError("JSON must contain a 'domains' list.")
                        st.session_state.ext_snapshot = parsed
                        st.session_state.manual_snapshot_active = True
                        st.session_state.last_sync_key = None
                        st.success(f"Loaded manual browser snapshot ({len(parsed['domains'])} domain(s))!")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Invalid JSON: {exc}")

        if isinstance(st.session_state.ext_snapshot, dict) and "domains" in st.session_state.ext_snapshot:
            for d in st.session_state.ext_snapshot["domains"]:
                records.append({
                    "entity": str(d.get("domain", "unknown")),
                    "entity_type": "website",
                    "bytes_total": int(d.get("bytes", 0) or 0),
                    "bytes_background": int(d.get("backgroundBytes", 0) or 0),
                    "rate_kbps": float(d.get("lastRateKBps", 0.0) or 0.0),
                    "data_classification": "Estimated (Browser MV3)",
                })
            if not records:
                st.info("Snapshot loaded, but 0 domains have been recorded yet. Browse any website in Chrome and copy/sync again.")
        else:
            st.info(
                "No browser extension snapshot received yet. Install the Chrome/Edge or Firefox extension, "
                "browse any website, or switch to **Interactive Demo (Simulated)**.",
                title="Waiting for Browser Telemetry",
            )
            st.page_link("app_pages/downloads_setup.py", label="Download Browser Extensions & Local Companion", icon=":material/download:")

    elif selected_source == "Interactive Demo (Simulated)":
        classification_label = "Simulated"
        st.warning(
            "You are viewing **Simulated** demo telemetry for interactive evaluation. Switch to **Extension Snapshot** for genuine browser activity.",
            title="Interactive Demo Mode (Simulated Data)",
        )
        if st.button("Simulate Next Traffic Tick", icon=":material/refresh:"):
            st.session_state.demo_tick += 1
            st.session_state.last_sync_key = None
        records = build_demo_items(st.session_state.demo_tick)

    else:  # Local Companion (OS) - local host OR cloud-bridged authenticated companion
        classification_label = "Measured (OS NIC Totals) | Active Sockets (Per-Process Bytes Unavailable)"
        if st.session_state.is_public_mode:
            os_sample = st.session_state.get("cloud_os_sample")
            st.session_state.os_sample = os_sample
            st.info(
                "**No Double Counting:** Browser traffic is already included inside **Measured Windows NIC** totals. "
                "Browser extension bytes and OS NIC bytes are never added together.",
                title="Cloud OS Bridge Active (No Double Counting)",
            )
            if not st.session_state.get("cloud_os_connected") and st.session_state.get("cloud_os_error"):
                st.warning(f"Local Companion Bridge: {st.session_state.get('cloud_os_error')}")
        else:
            os_sample = st.session_state.get("os_sample")
            if is_active:
                try:
                    resp = httpx.get(f"{COMPANION_URL}/api/system/sample", headers=_companion_headers(), timeout=1.2)
                    os_sample = resp.json()
                    st.session_state.os_sample = os_sample
                except Exception:
                    os_sample = None

        if os_sample and "system_nic" in os_sample:
            nic = os_sample["system_nic"]
            caps = os_sample.get("capabilities", {})
            per_app_ok = bool(os_sample.get("per_app_bytes_available"))
            apps = os_sample.get("applications", [])
            sync_time = dt.datetime.fromtimestamp(os_sample.get("timestamp", dt.datetime.now().timestamp())).strftime("%Y-%m-%d %H:%M:%S")
            bridge_note = " via Extension Bridge" if st.session_state.is_public_mode else ""
            st.success(
                f"Connected ({os_sample.get('backend')}{bridge_note}) • Last Sync: `{sync_time}` — "
                f"Download: **{nic.get('download_kbps', 0)} KB/s** ({nic.get('session_recv_mb', 0):.2f} MB) | "
                f"Upload: **{nic.get('upload_kbps', 0)} KB/s** ({nic.get('session_sent_mb', 0):.2f} MB) [Measured]",
                title="Measured OS NIC Activity (Auto-Refreshing Every 5s)",
            )

            # Optional Admin ETW Per-Application control with explicit consent (local host only)
            if not st.session_state.is_public_mode:
                with st.container(border=True):
                    etw_c1, etw_c2 = st.columns([3, 1], vertical_alignment="center")
                    with etw_c1:
                        if per_app_ok:
                            st.markdown("**Windows ETW Per-Application Monitoring:** `Active (Measured)`")
                        elif caps.get("is_admin"):
                            st.markdown("**Windows ETW Per-Application Monitoring:** `Ready (Administrator privileges detected)`")
                        else:
                            st.markdown(
                                "**Windows ETW Per-Application Monitoring:** `Unavailable (Unverified in Standard-User Mode)` — "
                                "Per-application ETW monitoring is an optional advanced feature requiring the installed Windows Service "
                                "(`BandwidthInspectorService`) with Administrator privileges. System-wide NIC monitoring and browser extension "
                                "synchronization remain active without administrator privileges."
                            )
                    with etw_c2:
                        if caps.get("is_admin") and not per_app_ok:
                            etw_consent = st.checkbox("Consent to ETW capture", key="etw_admin_consent")
                            if st.button("Enable ETW Per-App", type="primary", disabled=not etw_consent, width="stretch"):
                                httpx.post(
                                    f"{COMPANION_URL}/api/system/etw",
                                    json={"enable": True, "user_consent": True},
                                    headers=_companion_headers(),
                                    timeout=2.0,
                                )
                                st.rerun()
                        elif per_app_ok:
                            if st.button("Stop ETW Capture", width="stretch"):
                                httpx.post(
                                    f"{COMPANION_URL}/api/system/etw",
                                    json={"enable": False, "user_consent": True},
                                    headers=_companion_headers(),
                                    timeout=2.0,
                                )
                                st.rerun()
                            if st.button("Revoke ETW Consent", width="stretch"):
                                httpx.post(
                                    f"{COMPANION_URL}/api/system/etw",
                                    json={"enable": False, "revoke_consent": True},
                                    headers=_companion_headers(),
                                    timeout=2.0,
                                )
                                st.rerun()

            if per_app_ok and apps:
                classification_label = "Measured (Windows ETW Per-Application)"
                for app in apps:
                    records.append({
                        "entity": app["app_name"],
                        "entity_type": "application",
                        "bytes_total": int(app.get("total_bytes", 0)),
                        "bytes_background": 0,
                        "rate_kbps": float(app.get("rate_kbps", 0.0)),
                        "download_mb": float(app.get("download_mb", 0.0)),
                        "upload_mb": float(app.get("upload_mb", 0.0)),
                        "internet_mb": float(app.get("internet_mb", 0.0)),
                        "local_mb": float(app.get("local_mb", 0.0)),
                        "process_count": int(app.get("process_count", 1)),
                        "data_classification": "Measured (Windows ETW)",
                    })
            else:
                # Feed Measured OS NIC totals to orchestrator (never treat socket counts as bytes)
                records.append({
                    "entity": "Windows NIC (System-Wide)",
                    "entity_type": "nic",
                    "bytes_total": int(nic.get("session_total_bytes", 0)),
                    "bytes_background": 0,
                    "rate_kbps": float(nic.get("total_rate_kbps", 0.0)),
                    "download_mb": float(nic.get("session_recv_mb", 0.0)),
                    "upload_mb": float(nic.get("session_sent_mb", 0.0)),
                    "data_classification": "Measured",
                })
        elif not is_active and os_sample and "system_nic" in os_sample:
            nic = os_sample["system_nic"]
            st.info(f"Monitoring Paused — Last Measured Session Total: {nic.get('session_total_mb', 0):.2f} MB")
            records.append({
                "entity": "Windows NIC (System-Wide)",
                "entity_type": "nic",
                "bytes_total": int(nic.get("session_total_bytes", 0)),
                "bytes_background": 0,
                "rate_kbps": 0.0,
                "download_mb": float(nic.get("session_recv_mb", 0.0)),
                "upload_mb": float(nic.get("session_sent_mb", 0.0)),
                "data_classification": "Measured",
            })
        else:
            st.error(
                "Local Windows Companion is **Unavailable** on `127.0.0.1:8765`. "
                "Start the portable launcher (`BandwidthInspectorPortable.exe`) or the Windows Telemetry Service to enable OS-level NIC monitoring.",
                title="Local Companion Unavailable",
            )

    st.session_state.latest_records = records
    st.session_state.latest_classification = classification_label

    # Deduplicate cumulative snapshot analysis so unchanged snapshots are not re-counted
    if records and is_active:
        if selected_source == "Extension Snapshot" and st.session_state.ext_snapshot:
            snap_key = (
                "ext",
                st.session_state.ext_snapshot.get("timestamp"),
                st.session_state.ext_snapshot.get("total_bytes"),
                st.session_state.hotspot_mode,
                st.session_state.auto_investigate,
            )
        elif selected_source == "Interactive Demo (Simulated)":
            snap_key = ("demo", st.session_state.demo_tick, st.session_state.hotspot_mode, st.session_state.auto_investigate)
        else:
            nic_bytes = records[0].get("bytes_total", 0)
            nic_rate = records[0].get("rate_kbps", 0.0)
            snap_key = ("os", nic_bytes, nic_rate, st.session_state.hotspot_mode, st.session_state.auto_investigate)

        if st.session_state.get("last_sync_key") != snap_key or st.session_state.get("last_analysis") is None:
            st.session_state.last_sync_key = snap_key
            st.session_state.last_analysis = st.session_state.orchestrator.analyze_snapshot(
                records,
                spike_threshold_kbps=float(st.session_state.spike_threshold_kbps),
                data_limit_mb=float(st.session_state.data_limit_mb),
                hotspot_mode=bool(st.session_state.hotspot_mode),
                auto_investigate=bool(st.session_state.auto_investigate),
                use_groq=False,
                user_consent=False,
                allow_env_key=not st.session_state.is_public_mode,
                export_dir=st.session_state.export_dir,
            )
        analysis = st.session_state.last_analysis
    else:
        analysis = st.session_state.get("last_analysis") or {
            "total_mb": 0.0,
            "background_mb": 0.0,
            "anomalies": [],
            "recommendations": [],
            "investigations": [],
            "mcp_executions": [],
        }

    # KPI Row (show Unavailable instead of 0.00 MB when OS background traffic cannot be measured)
    is_os_mode = selected_source == "Local Companion (OS)"
    os_procs = (st.session_state.get("os_sample") or {}).get("processes", []) if is_os_mode else []
    bg_display = "Unavailable" if is_os_mode else f"{analysis['background_mb']:.2f} MB"
    bg_help = "OS NIC counters do not separate foreground vs. background tab traffic." if is_os_mode else None
    entity_count_display = str(len(os_procs)) if is_os_mode else str(len(records))

    with st.container(horizontal=True):
        st.metric("Total Data", f"{analysis['total_mb']:.2f} MB", border=True, help=f"Classification: {classification_label}")
        st.metric("Background Traffic", bg_display, border=True, help=bg_help)
        st.metric("Active Processes" if is_os_mode else "Active Entities", entity_count_display, border=True)
        st.metric("AI Alerts", str(len(analysis["anomalies"])), border=True)

    if records:
        df = pd.DataFrame(records)
        df["total_mb"] = (df["bytes_total"] / (1024 * 1024)).round(3)
        df["background_mb"] = (df["bytes_background"] / (1024 * 1024)).round(3)

        col_chart, col_alerts = st.columns([3, 2])
        with col_chart:
            with st.container(border=True):
                st.subheader(f"Bandwidth Overview ({classification_label})", anchor=False)
                if is_os_mode and "internet_mb" in df.columns:
                    app_chart_df = df[["entity", "download_mb", "upload_mb"]].head(8)
                    st.echarts_chart(
                        {
                            "legend": {},
                            "tooltip": {"trigger": "axis"},
                            "dataset": {"source": app_chart_df},
                            "xAxis": {"type": "category"},
                            "yAxis": {"type": "value", "name": "MB"},
                            "series": [
                                {"type": "bar", "name": "Download MB", "encode": {"x": "entity", "y": "download_mb"}},
                                {"type": "bar", "name": "Upload MB", "encode": {"x": "entity", "y": "upload_mb"}},
                            ],
                        },
                        height=320,
                        alt="Measured Windows ETW per-application download and upload in MB",
                    )
                elif is_os_mode:
                    nic_chart_df = pd.DataFrame([
                        {"direction": "Download (Measured)", "mb": float(records[0].get("download_mb", 0.0))},
                        {"direction": "Upload (Measured)", "mb": float(records[0].get("upload_mb", 0.0))},
                    ])
                    st.echarts_chart(
                        {
                            "legend": {},
                            "tooltip": {"trigger": "axis"},
                            "dataset": {"source": nic_chart_df},
                            "xAxis": {"type": "category"},
                            "yAxis": {"type": "value", "name": "Session MB"},
                            "series": [{"type": "bar", "name": "Measured Session MB", "encode": {"x": "direction", "y": "mb"}}],
                        },
                        height=320,
                        alt="Measured Windows NIC session download and upload in MB",
                    )
                else:
                    chart_df = df[["entity", "total_mb", "background_mb"]].head(8)
                    st.echarts_chart(
                        {
                            "legend": {},
                            "tooltip": {"trigger": "axis"},
                            "dataset": {"source": chart_df},
                            "xAxis": {"type": "category"},
                            "yAxis": {"type": "value", "name": "MB"},
                            "series": [
                                {"type": "bar", "name": "Total MB", "encode": {"x": "entity", "y": "total_mb"}},
                                {"type": "bar", "name": "Background MB", "encode": {"x": "entity", "y": "background_mb"}},
                            ],
                        },
                        height=320,
                        alt="Top bandwidth consumers comparing total MB and background MB",
                    )

        with col_alerts:
            with st.container(border=True):
                st.subheader("AI Anomalies & Recommendations", anchor=False)
                if not analysis["anomalies"]:
                    st.success("No bandwidth anomalies detected under current thresholds.")
                else:
                    for a in analysis["anomalies"][:5]:
                        st.warning(f"**{a['type']}** — {a['message']}")
                    for rec in analysis["recommendations"][:4]:
                        st.caption(f"• {rec}")
                if analysis.get("investigations"):
                    with st.expander("Autonomous AI Investigations & MCP Evidence", expanded=True):
                        for inv in analysis["investigations"]:
                            st.markdown(f"**{inv['entity']}** (`{inv.get('mode_label', inv['mode'])}`)")
                            st.caption(inv["explanation"])
                        if analysis.get("mcp_executions"):
                            st.caption(f"Real MCP tools executed: {len(analysis['mcp_executions'])} (logged in Advanced / Developer Tools).")

        with st.container(border=True):
            head_l, head_r = st.columns([3, 1], vertical_alignment="center")
            with head_l:
                st.subheader("Detailed Breakdown & Actions", anchor=False)
            with head_r:
                csv_data = generate_usage_report(records, memory=st.session_state.memory)
                st.download_button(
                    "Export CSV",
                    data=csv_data,
                    file_name="bandwidth-inspector-report.csv",
                    mime="text/csv",
                    icon=":material/download:",
                    width="stretch",
                )

            if is_os_mode and "internet_mb" in df.columns:
                st.dataframe(
                    df[["entity", "process_count", "download_mb", "upload_mb", "total_mb", "internet_mb", "local_mb", "rate_kbps", "data_classification"]],
                    hide_index=True,
                    width="stretch",
                    alt="Measured Windows ETW per-application bandwidth with Internet vs local network split",
                )
            elif is_os_mode:
                st.dataframe(
                    df[["entity", "entity_type", "download_mb", "upload_mb", "total_mb", "rate_kbps", "data_classification"]],
                    hide_index=True,
                    width="stretch",
                    alt="Measured Windows NIC session download, upload, and total data",
                )
                if os_procs:
                    st.markdown("**Active Windows Processes & Sockets** *(Per-process NIC bytes are Unavailable without Admin ETW/Npcap)*")
                    proc_df = pd.DataFrame(os_procs)
                    proc_cols = [
                        c
                        for c in ("pid", "name", "connections", "established", "per_process_bandwidth", "protected_system_process")
                        if c in proc_df.columns
                    ]
                    st.dataframe(
                        proc_df[proc_cols],
                        hide_index=True,
                        width="stretch",
                        alt="Active Windows processes with inet sockets and per-process bandwidth availability",
                    )
            else:
                st.dataframe(
                    df[["entity", "entity_type", "total_mb", "background_mb", "rate_kbps", "data_classification"]],
                    hide_index=True,
                    width="stretch",
                    alt="Detailed bandwidth usage table with data classification",
                )

            act_c1, act_c2, act_c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
            with act_c1:
                selected_entity = st.selectbox("Select entity for action", options=df["entity"].tolist(), key="live_action_entity")
            with act_c2:
                if st.button("Explain Entity", icon=":material/psychology:", width="stretch"):
                    row = df[df["entity"] == selected_entity].iloc[0].to_dict()
                    res = explain_with_agent(
                        selected_entity,
                        row,
                        st.session_state.memory,
                        allow_env_key=not st.session_state.is_public_mode,
                        export_dir=st.session_state.export_dir,
                    )
                    st.info(res["explanation"], title=f"Agent Explanation ({res.get('mode_label', res['mode'])})")
            with act_c3:
                if st.button("Trust Website/App", icon=":material/verified_user:", width="stretch"):
                    st.session_state.memory.trust_entity(selected_entity, "website")
                    st.success(f"Added `{selected_entity}` to trusted memory.")


render_live_telemetry(data_source)
