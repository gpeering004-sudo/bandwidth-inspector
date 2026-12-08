"""Restricted Filesystem MCP Server for Bandwidth Inspector.

Strictly sandboxed to ./exports (or BI_EXPORT_DIR) with path-traversal protection.
"""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

EXPORT_ROOT = Path(os.getenv("BI_EXPORT_DIR", "exports")).resolve()
EXPORT_ROOT.mkdir(parents=True, exist_ok=True)

mcp = MCPServer("bandwidth-filesystem")


def _safe_path(filename: str) -> Path:
    candidate = (EXPORT_ROOT / Path(filename).name).resolve()
    if EXPORT_ROOT not in candidate.parents and candidate != EXPORT_ROOT:
        raise ValueError("Access outside sandboxed exports directory is forbidden.")
    return candidate


@mcp.tool()
def list_exported_reports() -> list[str]:
    """List exported report files in the sandboxed exports directory."""
    return sorted(p.name for p in EXPORT_ROOT.iterdir() if p.is_file())


@mcp.tool()
def save_report_file(filename: str, content: str) -> dict[str, str]:
    """Save a CSV or Markdown report inside the sandboxed exports directory."""
    target = _safe_path(filename)
    target.write_text(content, encoding="utf-8")
    return {"status": "saved", "path": str(target.name), "bytes": str(len(content.encode("utf-8")))}


@mcp.tool()
def read_report_file(filename: str) -> str:
    """Read a report file from the sandboxed exports directory."""
    target = _safe_path(filename)
    if not target.exists():
        raise FileNotFoundError(f"Report '{target.name}' not found.")
    return target.read_text(encoding="utf-8")


if __name__ == "__main__":
    mcp.run()
