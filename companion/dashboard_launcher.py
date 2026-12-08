"""Standalone Streamlit Dashboard & Frozen MCP Launcher for Bandwidth Inspector."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def _run_mcp_server(server_name: str) -> int:
    bundle_dir = _bundle_dir()
    if str(bundle_dir) not in sys.path:
        sys.path.insert(0, str(bundle_dir))
    if server_name == "sqlite":
        from mcp_servers.sqlite_server import mcp
        mcp.run()
        return 0
    if server_name == "filesystem":
        from mcp_servers.filesystem_server import mcp
        mcp.run()
        return 0
    if server_name == "fetch":
        from mcp_servers.fetch_server import mcp
        mcp.run()
        return 0
    raise ValueError(f"Unknown MCP server: {server_name}")


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--mcp-server":
        raise SystemExit(_run_mcp_server(sys.argv[2]))

    bundle_dir = _bundle_dir()
    os.chdir(bundle_dir)
    app_path = str(bundle_dir / "streamlit_app.py")

    from streamlit.web import cli as stcli

    sys.argv = [
        "streamlit",
        "run",
        app_path,
        "--server.port=8501",
        "--server.address=127.0.0.1",
        "--server.headless=true",
        "--global.developmentMode=false",
    ]
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
