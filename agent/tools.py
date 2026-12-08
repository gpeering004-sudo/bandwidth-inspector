"""Agentic AI tools for Bandwidth Inspector.

Implements:
- Network inspection (system interface & connection summary via psutil)
- Bandwidth calculation (rates, background share, hotspot compliance)
- DNS/IP lookup (requires explicit user consent before external lookup)
- Report generation (CSV & Markdown summary)
"""

from __future__ import annotations

import csv
import io
import socket
import time
from typing import Any

import httpx
import psutil

from agent.memory import CRITICAL_SYSTEM_PROCESSES, MemoryStore


def calculate_bandwidth_metrics(
    bytes_total: int,
    elapsed_seconds: float,
    bytes_background: int = 0,
) -> dict[str, Any]:
    """Calculate bandwidth rates and background traffic percentage."""
    elapsed = max(elapsed_seconds, 1.0)
    kbps = (bytes_total / 1024.0) / elapsed
    mbps = (bytes_total * 8.0) / (1_000_000.0 * elapsed)
    bg_pct = (bytes_background / bytes_total * 100.0) if bytes_total > 0 else 0.0
    return {
        "total_mb": round(bytes_total / (1024 * 1024), 3),
        "rate_kbps": round(kbps, 2),
        "rate_mbps": round(mbps, 3),
        "background_mb": round(bytes_background / (1024 * 1024), 3),
        "background_pct": round(bg_pct, 1),
    }


def inspect_local_network_interfaces(memory: MemoryStore | None = None) -> dict[str, Any]:
    """Inspect local OS network interfaces and active socket counts via psutil.

    Returns Measured OS interface counters (only valid on the machine running Python).
    """
    counters = psutil.net_io_counters(pernic=True)
    interfaces = []
    for name, c in counters.items():
        if c.bytes_sent == 0 and c.bytes_recv == 0:
            continue
        interfaces.append({
            "interface": name,
            "bytes_sent": c.bytes_sent,
            "bytes_recv": c.bytes_recv,
            "packets_sent": c.packets_sent,
            "packets_recv": c.packets_recv,
            "errin": c.errin,
            "errout": c.errout,
            "data_classification": "Measured",
        })

    result = {
        "timestamp": time.time(),
        "data_classification": "Measured",
        "interfaces": interfaces,
    }
    if memory:
        memory.log_activity("tool", "inspect_local_network_interfaces", {"interface_count": len(interfaces)})
    return result


def dns_ip_lookup(domain_or_ip: str, user_consent: bool = False, memory: MemoryStore | None = None) -> dict[str, Any]:
    """Perform DNS resolution and optional external IP/ASN lookup.

    External IP metadata lookup is strictly gated behind `user_consent=True`.
    """
    target = domain_or_ip.strip()
    if not user_consent:
        if memory:
            memory.log_activity(
                "tool",
                "dns_ip_lookup",
                {"target": target, "blocked": "User consent required for external DNS/IP lookup"},
                status="blocked",
            )
        return {
            "target": target,
            "status": "consent_required",
            "message": "External DNS/IP lookup requires explicit user consent.",
            "data_classification": "Unavailable",
        }

    ip_addr = None
    try:
        ip_addr = socket.gethostbyname(target)
    except OSError as exc:
        if memory:
            memory.log_activity("tool", "dns_ip_lookup", {"target": target, "error": str(exc)}, status="error")
        return {"target": target, "status": "error", "error": str(exc), "data_classification": "Unavailable"}

    geo_info: dict[str, Any] = {}
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(f"https://ipapi.co/{ip_addr}/json/")
            if resp.status_code == 200:
                data = resp.json()
                geo_info = {
                    "org": data.get("org"),
                    "asn": data.get("asn"),
                    "country": data.get("country_name"),
                    "city": data.get("city"),
                }
    except Exception:
        geo_info = {"note": "External IP metadata unavailable offline; local DNS succeeded."}

    result = {
        "target": target,
        "ip": ip_addr,
        "metadata": geo_info,
        "status": "ok",
        "data_classification": "Measured",
    }
    if memory:
        memory.log_activity("tool", "dns_ip_lookup", result)
    return result


def generate_usage_report(records: list[dict[str, Any]], memory: MemoryStore | None = None) -> str:
    """Generate a CSV report from usage records with explicit data classification."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["entity", "entity_type", "total_mb", "background_mb", "rate_kbps", "data_classification"])
    for r in records:
        total_mb = round(r.get("bytes_total", 0) / (1024 * 1024), 3)
        bg_mb = round(r.get("bytes_background", 0) / (1024 * 1024), 3)
        writer.writerow([
            r.get("entity", "unknown"),
            r.get("entity_type", "website"),
            total_mb,
            bg_mb,
            r.get("rate_kbps", 0),
            r.get("data_classification", "Estimated"),
        ])
    if memory:
        memory.log_activity("tool", "generate_usage_report", {"row_count": len(records)})
    return buf.getvalue()


def is_critical_system_process(process_name: str) -> bool:
    """Return True if process_name is a protected Windows system process."""
    return process_name.strip().lower() in CRITICAL_SYSTEM_PROCESSES
