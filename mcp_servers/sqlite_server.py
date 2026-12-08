"""Real MCP Server for SQLite Memory (Bandwidth Inspector)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from mcp.server.mcpserver import MCPServer

from agent.memory import MemoryStore

DB_PATH = Path(os.getenv("BI_DB_PATH", "data/bandwidth_inspector.db"))
mcp = MCPServer("bandwidth-sqlite")


def _store() -> MemoryStore:
    return MemoryStore(DB_PATH)


@mcp.tool()
def query_usage_history(limit: int = 20) -> list[dict[str, Any]]:
    """Query recent bandwidth usage records from local SQLite memory."""
    return _store().get_recent_usage(limit=limit)


@mcp.tool()
def list_trusted_entities() -> list[dict[str, Any]]:
    """List trusted websites and applications stored in SQLite memory."""
    return _store().get_trusted_entities()


@mcp.tool()
def add_trusted_entity(entity: str, entity_type: str = "website") -> dict[str, str]:
    """Add a website or application to the trusted allowlist."""
    _store().trust_entity(entity, entity_type)
    return {"status": "trusted", "entity": entity, "entity_type": entity_type}


@mcp.tool()
def get_recent_alerts(limit: int = 20) -> list[dict[str, Any]]:
    """Retrieve recent deduplicated bandwidth alerts from SQLite memory."""
    return _store().get_alerts(limit=limit)


if __name__ == "__main__":
    mcp.run()
