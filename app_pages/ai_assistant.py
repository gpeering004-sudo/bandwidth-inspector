"""AI Internet Assistant — Plain-language autonomous internet usage investigator."""

from __future__ import annotations

from typing import Any

import streamlit as st

from agent.llm import explain_with_agent
from agent.tools import dns_ip_lookup
from mcp_servers.client import call_mcp_tool

st.title("AI Internet Assistant", icon=":material/smart_toy:", anchor=False)
st.caption("Plain-language answers about what is eating your internet, powered by local memory, MCP tools, and optional Groq AI.")

memory = st.session_state.memory
records: list[dict[str, Any]] = st.session_state.get("latest_records", [])
classification: str = st.session_state.get("latest_classification", "Unavailable")

with st.container(border=True):
    col_info, col_opt = st.columns([2, 1], vertical_alignment="center")
    with col_info:
        if records:
            st.markdown(f"**Telemetry Ready:** {len(records)} active item(s) • Data Classification: `{classification}`")
        else:
            st.info(
                "No live telemetry loaded yet. Load your browser extension snapshot or turn on **Interactive Demo (Simulated)** "
                "on the **Live Dashboard** first — Bandwidth Inspector never fabricates bandwidth numbers.",
                title="Telemetry Unavailable",
            )
    with col_opt:
        use_groq = st.checkbox("Use Groq Cloud AI (Optional)", value=False, key="ai_use_groq")
        consent_llm = st.checkbox(
            "I consent to sending summary stats to Groq",
            value=False,
            disabled=not use_groq,
            key="ai_consent_groq",
        )
        groq_key = ""
        if use_groq:
            groq_key = st.text_input(
                "Groq API Key (session-only)" if st.session_state.is_public_mode else "Optional Groq API Key (.env used if blank)",
                type="password",
                key="ai_groq_key",
            )

    investigate_clicked = st.button(
        "Investigate My Internet Usage",
        type="primary",
        icon=":material/search_insights:",
        width="stretch",
        disabled=not bool(records),
    )


def _summarize_plain_language(recs: list[dict[str, Any]], data_cls: str, hotspot_on: bool) -> dict[str, str]:
    total_mb = sum(r.get("bytes_total", 0) for r in recs) / (1024 * 1024)
    bg_mb = sum(r.get("bytes_background", 0) for r in recs) / (1024 * 1024)
    sorted_recs = sorted(recs, key=lambda x: x.get("bytes_total", 0), reverse=True)
    top = sorted_recs[0] if sorted_recs else None
    bg_sites = [r["entity"] for r in sorted_recs if r.get("bytes_background", 0) >= 1_048_576]

    # 1. What is consuming my internet?
    if top and top.get("bytes_total", 0) > 0:
        top_mb = top["bytes_total"] / (1024 * 1024)
        q1 = (
            f"Your top consumer right now is **{top['entity']}** (~{top_mb:.1f} MB at {top.get('rate_kbps', 0):.0f} KB/s, "
            f"*{data_cls}*). Across all {len(recs)} tracked items, total usage is **{total_mb:.1f} MB**."
        )
    else:
        q1 = (
            f"Total tracked data is **{total_mb:.1f} MB** (*{data_cls}*). "
            "Per-process byte totals are unavailable without ETW/Npcap, though active socket counts are visible."
        )

    # 2. Why is my internet data being consumed?
    reasons = []
    for r in sorted_recs[:3]:
        name = r["entity"].lower()
        if any(k in name for k in ("youtube", "netflix", "twitch", "video", "stream")):
            reasons.append(f"**{r['entity']}** is streaming video or media")
        elif any(k in name for k in ("meet", "zoom", "teams")):
            reasons.append(f"**{r['entity']}** is running live audio/video conferencing")
        elif r.get("rate_kbps", 0) >= 512:
            reasons.append(f"**{r['entity']}** is downloading large assets ({r.get('rate_kbps', 0):.0f} KB/s)")
    if not reasons:
        reasons.append("normal web browsing, page assets, and periodic background refreshes")
    q2 = "Main drivers: " + "; ".join(reasons) + "."

    # 3. Which websites are using background data?
    if bg_sites:
        q3 = (
            f"**{', '.join(bg_sites[:4])}** used **{bg_mb:.1f} MB** (*{data_cls}*) while their tabs were in the background "
            "(not the active tab you were viewing)."
        )
    else:
        q3 = f"Background tab usage is low (**{bg_mb:.1f} MB**, *{data_cls}*). No heavy background website activity detected."

    # 4. How can I reduce unnecessary consumption?
    tips = []
    if bg_sites:
        tips.append(f"Close or mute inactive background tabs such as **{bg_sites[0]}**.")
    if top and top.get("rate_kbps", 0) >= 512:
        tips.append(f"Lower video playback quality or pause downloads on **{top['entity']}**.")
    if hotspot_on:
        tips.append("Hotspot Data-Saving Mode is already active — keep background tabs closed to stay within your limit.")
    else:
        tips.append("Turn on **Hotspot Mode** in Settings or on the Live Dashboard if you are on a metered connection.")
    q4 = " ".join(f"• {t}" for t in tips)

    return {"q1": q1, "q2": q2, "q3": q3, "q4": q4}


if investigate_clicked and records:
    with st.spinner("Running autonomous investigation and querying MCP memory..."):
        mcp_results = []
        try:
            mcp_results.append(call_mcp_tool("sqlite", "list_trusted_entities", {}, memory=memory, export_dir=st.session_state.export_dir))
            mcp_results.append(call_mcp_tool("sqlite", "get_recent_alerts", {"limit": 5}, memory=memory, export_dir=st.session_state.export_dir))
        except Exception as exc:
            st.warning(f"Background MCP memory check skipped: {exc}")

        answers = _summarize_plain_language(records, classification, bool(st.session_state.hotspot_mode))
        top_entity = max(records, key=lambda r: r.get("bytes_total", 0))
        ai_res = explain_with_agent(
            entity=top_entity["entity"],
            stats=top_entity,
            memory=memory,
            use_groq=use_groq,
            user_consent=consent_llm,
            groq_api_key=groq_key or None,
            allow_env_key=not st.session_state.is_public_mode,
            export_dir=st.session_state.export_dir,
        )

        # Save plain-language report via Filesystem MCP
        try:
            report_md = (
                f"# Bandwidth Inspector Investigation\n\n"
                f"**Classification:** {classification}\n\n"
                f"## What is consuming my internet?\n{answers['q1']}\n\n"
                f"## Why is my internet data being consumed?\n{answers['q2']}\n\n"
                f"## Which websites are using background data?\n{answers['q3']}\n\n"
                f"## How can I reduce unnecessary consumption?\n{answers['q4']}\n\n"
                f"## AI Deep-Dive ({ai_res.get('mode_label', ai_res['mode'])})\n{ai_res['explanation']}\n"
            )
            mcp_results.append(
                call_mcp_tool(
                    "filesystem",
                    "save_report_file",
                    {"filename": "latest_investigation.md", "content": report_md},
                    memory=memory,
                    export_dir=st.session_state.export_dir,
                )
            )
        except Exception:
            pass

        st.session_state.last_assistant_report = {
            "answers": answers,
            "ai_res": ai_res,
            "mcp_count": len(mcp_results) + len(ai_res.get("tool_calls", [])),
        }

if "last_assistant_report" in st.session_state:
    rep = st.session_state.last_assistant_report
    ans = rep["answers"]
    ai_res = rep["ai_res"]

    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.subheader("1. What is consuming my internet?", anchor=False)
            st.markdown(ans["q1"])
        with st.container(border=True):
            st.subheader("3. Which websites are using background data?", anchor=False)
            st.markdown(ans["q3"])
    with c2:
        with st.container(border=True):
            st.subheader("2. Why is my internet data being consumed?", anchor=False)
            st.markdown(ans["q2"])
        with st.container(border=True):
            st.subheader("4. How can I reduce unnecessary consumption?", anchor=False)
            st.markdown(ans["q4"])

    with st.container(border=True):
        st.subheader(f"AI Deep-Dive ({ai_res.get('mode_label', ai_res['mode'])})", anchor=False)
        st.markdown(ai_res["explanation"])
        st.caption(f"Background MCP & tool checks completed: {rep['mcp_count']} (details available in Advanced / Developer Tools).")

with st.expander("Check a Specific Website (Optional Consent-Gated DNS/IP Lookup)"):
    dns_target = st.text_input("Website or IP address", value="cloudflare.com", key="ai_dns_target")
    dns_consent = st.checkbox("I consent to external DNS/IP metadata lookup", value=False, key="ai_dns_consent")
    if st.button("Look Up Website", icon=":material/dns:"):
        out = dns_ip_lookup(dns_target, user_consent=dns_consent, memory=memory)
        st.json(out)
