"""Settings — Thresholds, Hotspot Mode, Trusted Sites, and Privacy Controls."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

st.title("Settings", icon=":material/settings:", anchor=False)
st.caption("Configure bandwidth alerts, Hotspot Data-Saving Mode, trusted websites, and local data retention.")

memory = st.session_state.memory

col1, col2 = st.columns(2)

with col1:
    with st.container(border=True):
        st.subheader("Monitoring & Alert Thresholds", anchor=False)
        st.session_state.monitoring_state = st.segmented_control(
            "Monitoring status",
            ["active", "paused"],
            default=st.session_state.monitoring_state,
            format_func=lambda v: "Active" if v == "active" else "Paused",
        )
        st.session_state.hotspot_mode = st.toggle(
            "Hotspot Data-Saving Mode",
            value=st.session_state.hotspot_mode,
            help="Reduces spike and data-limit thresholds by 60% for metered connections.",
        )
        st.session_state.auto_investigate = st.toggle(
            "Auto AI Investigation on Anomalies",
            value=st.session_state.auto_investigate,
            help="Automatically runs offline rule-based investigation & saves MCP reports when spikes occur.",
        )
        st.session_state.spike_threshold_kbps = st.slider(
            "Spike alert threshold (KB/s)",
            min_value=64,
            max_value=5000,
            value=st.session_state.spike_threshold_kbps,
            step=64,
        )
        st.session_state.data_limit_mb = st.slider(
            "Session data warning limit (MB)",
            min_value=50,
            max_value=5000,
            value=st.session_state.data_limit_mb,
            step=50,
        )

with col2:
    with st.container(border=True):
        st.subheader("Trusted Websites & Applications", anchor=False)
        st.caption("Trusted sites will not trigger spike or background-traffic alerts.")
        new_trust = st.text_input("Add domain or app name", placeholder="e.g. zoom.us")
        if st.button("Add to Trusted List", icon=":material/verified_user:"):
            if new_trust.strip():
                memory.trust_entity(new_trust.strip(), "website")
                st.success(f"Added `{new_trust.strip()}` to trusted memory.")
                st.rerun()

        trusted = memory.get_trusted_entities()
        if trusted:
            t_df = pd.DataFrame(trusted)
            t_df["added_at"] = [dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") for ts in t_df["added_ts"]]
            st.dataframe(t_df[["entity", "entity_type", "added_at"]], hide_index=True, width="stretch", alt="Trusted websites and apps")
            rem = st.selectbox("Remove trusted item", options=[t["entity"] for t in trusted])
            if st.button("Remove Selected", icon=":material/delete_outline:"):
                memory.untrust_entity(rem)
                st.rerun()
        else:
            st.caption("No trusted websites or apps yet.")

with st.container(border=True):
    st.subheader("Privacy & Local Data Retention", anchor=False)
    st.caption("All usage history and alerts are stored locally (and isolated per session in public mode). External AI requires explicit consent.")
    ret_days = st.number_input("Keep history for (days)", min_value=1, max_value=90, value=7)
    c_a, c_b = st.columns(2)
    with c_a:
        if st.button("Prune Old History", width="stretch"):
            deleted = memory.prune_history(int(ret_days))
            st.success(f"Removed {deleted} expired record(s).")
    with c_b:
        if st.button("Delete All Local History", type="secondary", width="stretch"):
            memory.delete_all_history()
            st.warning("All local usage, alert, and activity history deleted.")
            st.rerun()
