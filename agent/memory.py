"""Local SQLite memory store for Bandwidth Inspector.

Stores:
- Usage snapshots (websites, processes, system totals) with explicit data classification
- Trusted websites and trusted applications
- Alert history with deduplication timestamps
- Agent activity log (tool calls, memory retrieval, orchestration, MCP, LLM)
- Configurable retention policy and full history deletion
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path("data/bandwidth_inspector.db")

CRITICAL_SYSTEM_PROCESSES = frozenset({
    "system",
    "system idle process",
    "svchost.exe",
    "csrss.exe",
    "lsass.exe",
    "wininit.exe",
    "services.exe",
    "smss.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "registry",
    "memory compression",
    "fontdrvhost.exe",
    "sihost.exe",
    "taskhostw.exe",
    "audiodg.exe",
})


class MemoryStore:
    """Thread-safe SQLite memory store for Bandwidth Inspector."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS usage_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    source TEXT NOT NULL,
                    entity TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    bytes_total INTEGER NOT NULL DEFAULT 0,
                    bytes_background INTEGER NOT NULL DEFAULT 0,
                    rate_kbps REAL NOT NULL DEFAULT 0,
                    data_classification TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS trusted_entities (
                    entity TEXT PRIMARY KEY,
                    entity_type TEXT NOT NULL,
                    added_ts REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id TEXT PRIMARY KEY,
                    ts REAL NOT NULL,
                    alert_type TEXT NOT NULL,
                    entity TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    data_classification TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ok'
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def log_activity(self, category: str, action: str, details: Any, status: str = "ok") -> None:
        serialized = details if isinstance(details, str) else json.dumps(details, default=str)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO agent_activity_log (ts, category, action, details, status) VALUES (?, ?, ?, ?, ?)",
                (time.time(), category, action, serialized, status),
            )

    def get_activity_log(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, ts, category, action, details, status FROM agent_activity_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_usage(
        self,
        source: str,
        entity: str,
        entity_type: str,
        bytes_total: int,
        bytes_background: int = 0,
        rate_kbps: float = 0.0,
        data_classification: str = "Estimated",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_records
                (ts, source, entity, entity_type, bytes_total, bytes_background, rate_kbps, data_classification)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    time.time(),
                    source,
                    entity,
                    entity_type,
                    int(bytes_total),
                    int(bytes_background),
                    float(rate_kbps),
                    data_classification,
                ),
            )

    def get_recent_usage(self, limit: int = 50, entity_type: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if entity_type:
                rows = conn.execute(
                    "SELECT * FROM usage_records WHERE entity_type = ? ORDER BY id DESC LIMIT ?",
                    (entity_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM usage_records ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def trust_entity(self, entity: str, entity_type: str = "website") -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO trusted_entities (entity, entity_type, added_ts) VALUES (?, ?, ?)",
                (entity.lower().strip(), entity_type, time.time()),
            )
        self.log_activity("memory", "trust_entity", {"entity": entity, "entity_type": entity_type})

    def untrust_entity(self, entity: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM trusted_entities WHERE entity = ?", (entity.lower().strip(),))
        self.log_activity("memory", "untrust_entity", {"entity": entity})

    def get_trusted_entities(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT entity, entity_type, added_ts FROM trusted_entities ORDER BY added_ts DESC").fetchall()
        return [dict(r) for r in rows]

    def is_trusted(self, entity: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM trusted_entities WHERE entity = ?",
                (entity.lower().strip(),),
            ).fetchone()
        return row is not None

    def add_alert(
        self,
        alert_id: str,
        alert_type: str,
        entity: str,
        severity: str,
        message: str,
        data_classification: str = "Estimated",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO alerts (id, ts, alert_type, entity, severity, message, data_classification)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (alert_id, time.time(), alert_type, entity, severity, message, data_classification),
            )

    def get_alerts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM alerts ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def prune_history(self, retention_days: int = 7) -> int:
        cutoff = time.time() - max(1, retention_days) * 86400
        with self._connect() as conn:
            cur1 = conn.execute("DELETE FROM usage_records WHERE ts < ?", (cutoff,))
            cur2 = conn.execute("DELETE FROM alerts WHERE ts < ?", (cutoff,))
            deleted = (cur1.rowcount or 0) + (cur2.rowcount or 0)
        self.log_activity("memory", "prune_history", {"retention_days": retention_days, "deleted_rows": deleted})
        return deleted

    def delete_all_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM usage_records")
            conn.execute("DELETE FROM alerts")
            conn.execute("DELETE FROM agent_activity_log")
        self.log_activity("memory", "delete_all_history", "All local history cleared by user")
