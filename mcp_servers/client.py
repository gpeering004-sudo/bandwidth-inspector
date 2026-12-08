"""Real MCP Client using official `mcp` Python SDK (stdio_client + ClientSession)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.memory import MemoryStore

SERVER_SCRIPTS = {
    "sqlite": Path(__file__).parent / "sqlite_server.py",
    "filesystem": Path(__file__).parent / "filesystem_server.py",
    "fetch": Path(__file__).parent / "fetch_server.py",
}


async def call_mcp_tool_async(
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    memory: MemoryStore | None = None,
    export_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Connect to an MCP server over stdio, call tool, and log to MemoryStore."""
    script = SERVER_SCRIPTS.get(server_name)
    if not script or not script.exists():
        raise ValueError(f"Unknown MCP server: {server_name}")

    env = os.environ.copy()
    if memory is not None:
        env["BI_DB_PATH"] = str(memory.db_path.resolve())
    if export_dir is not None:
        env["BI_EXPORT_DIR"] = str(Path(export_dir).resolve())

    if getattr(sys, "frozen", False):
        params = StdioServerParameters(
            command=sys.executable,
            args=["--mcp-server", server_name],
            cwd=str(Path(sys.executable).resolve().parent),
            env=env,
        )
    else:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(script)],
            cwd=str(Path(__file__).resolve().parent.parent),
            env=env,
        )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments=arguments or {})
            contents = []
            for item in result.content:
                text = getattr(item, "text", None)
                if text is not None:
                    try:
                        contents.append(json.loads(text))
                    except json.JSONDecodeError:
                        contents.append(text)
                else:
                    contents.append(str(item))

            payload = {"server": server_name, "tool": tool_name, "result": contents}
            if memory:
                memory.log_activity(
                    "mcp",
                    f"{server_name}.{tool_name}",
                    {"args": arguments or {}, "items": len(contents), "result_preview": str(contents)[:200]},
                )
            return payload


def call_mcp_tool(
    server_name: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    memory: MemoryStore | None = None,
    export_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper for calling an MCP tool."""
    return asyncio.run(call_mcp_tool_async(server_name, tool_name, arguments, memory, export_dir=export_dir))
