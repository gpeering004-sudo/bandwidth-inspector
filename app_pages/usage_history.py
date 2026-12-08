"""Usage History & Reports page for Bandwidth Inspector."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd
import streamlit as st

from agent.tools import generate_usage_report

st.title("Usage History & Reports", icon=":material/history:", anchor=False)
st.caption("Review recorded usage, deduplicated alerts, and export CSV or Markdown investigation reports.")

memory = st.session_state.memory
export_dir: Path = st.session_state.export_dir

with st.container(border=True):
    head_l, head_r = st.columns([3, 1], vertical_alignment="center")
    with head_l:
        st.subheader("Recorded Bandwidth Usage", anchor=False)
    usage = memory.get_recent_usage(limit=100)
    with head_r:
        if usage:
            csv_text = generate_usage_report(usage, memory=memory)
            st.download_button(
                "Download CSV",
                data=csv_text,
                file_name="bandwidth-inspector-history.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
            )

    if usage:
        df = pd.DataFrame(usage)
        df["timestamp"] = [dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") for ts in df["ts"]]
        df["total_mb"] = (df["bytes_total"] / (1024 * 1024)).round(2)
        df["background_mb"] = (df["bytes_background"] / (1024 * 1024)).round(2)
        st.dataframe(
            df[["timestamp", "entity", "entity_type", "total_mb", "background_mb", "rate_kbps", "data_classification"]],
            hide_index=True,
            width="stretch",
            alt="Historical bandwidth usage records with data classification",
        )
    else:
        st.info("No usage history recorded in this session yet.")

col_a, col_b = st.columns(2)

with col_a:
    with st.container(border=True):
        st.subheader("Recent Alerts (Deduplicated)", anchor=False)
        alerts = memory.get_alerts(limit=30)
        if alerts:
            adf = pd.DataFrame(alerts)
            adf["timestamp"] = [dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") for ts in adf["ts"]]
            st.dataframe(
                adf[["timestamp", "alert_type", "entity", "severity", "message", "data_classification"]],
                hide_index=True,
                width="stretch",
                alt="Recent deduplicated bandwidth alerts",
            )
        else:
            st.caption("No alerts recorded yet.")

with col_b:
    with st.container(border=True):
        st.subheader("Saved Investigation Reports", anchor=False)
        files = sorted((p for p in export_dir.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
        if files:
            selected_file = st.selectbox("Select saved report", options=[f.name for f in files])
            target = export_dir / selected_file
            content = target.read_text(encoding="utf-8", errors="replace")
            st.download_button(
                f"Download {selected_file}",
                data=content,
                file_name=selected_file,
                icon=":material/download:",
            )
            st.text_area("Preview", value=content[:1500], height=180, disabled=True)
        else:
            st.caption("No saved investigation reports yet. Run **Investigate My Internet Usage** in the AI Internet Assistant.")
