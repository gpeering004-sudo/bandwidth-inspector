"""Build standalone Windows executables for Service, Tray, Dashboard, and Portable Launcher."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    dist_dir = root / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)

    # 1. Standalone Windows Service & Telemetry executable
    svc_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--console",
        "--name",
        "BandwidthInspectorService",
        "--distpath",
        str(dist_dir),
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "win32timezone",
        "--hidden-import",
        "servicemanager",
        str(root / "companion" / "windows_service.py"),
    ]
    print("Building BandwidthInspectorService.exe ...")
    subprocess.run(svc_cmd, check=True)

    # 2. Standalone Unprivileged System Tray executable
    tray_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--noconsole",
        "--name",
        "BandwidthInspectorTray",
        "--distpath",
        str(dist_dir),
        "--hidden-import",
        "httpx",
        "--hidden-import",
        "httpcore",
        "--hidden-import",
        "h11",
        "--hidden-import",
        "anyio",
        "--add-data",
        f"{root / 'extension' / 'icons'};extension/icons",
        str(root / "companion" / "tray.py"),
    ]
    print("Building BandwidthInspectorTray.exe ...")
    subprocess.run(tray_cmd, check=True)

    # 3. Standalone Streamlit Dashboard executable (comprehensive dependencies for all 5 pages, AI, MCP & reports)
    dash_hidden = [
        "httpx",
        "httpcore",
        "h11",
        "certifi",
        "idna",
        "sniffio",
        "anyio",
        "groq",
        "distro",
        "pydantic",
        "pydantic_core",
        "mcp",
        "mcp.types",
        "mcp.shared",
        "mcp.shared.session",
        "mcp.shared.exceptions",
        "mcp.server",
        "mcp.server.mcpserver",
        "mcp.server.stdio",
        "mcp.client",
        "mcp.client.stdio",
        "mcp.client.session",
        "sse_starlette",
        "starlette",
        "uvicorn",
        "psutil",
        "dotenv",
        "pandas",
        "pyarrow",
        "numpy",
        "PIL",
        "agent",
        "agent.memory",
        "agent.tools",
        "agent.orchestrator",
        "agent.llm",
        "companion",
        "companion.security",
        "mcp_servers",
        "mcp_servers.client",
        "mcp_servers.sqlite_server",
        "mcp_servers.filesystem_server",
        "mcp_servers.fetch_server",
    ]
    dash_collect = ["streamlit", "altair", "plotly", "groq", "httpx"]
    dash_meta = ["streamlit", "mcp", "groq", "httpx", "psutil", "pydantic", "pandas", "plotly", "altair", "python-dotenv"]

    dash_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--noconsole",
        "--name",
        "BandwidthInspectorDashboard",
        "--distpath",
        str(dist_dir),
    ]
    for pkg in dash_collect:
        dash_cmd.extend(["--collect-all", pkg])
    for mod in dash_hidden:
        dash_cmd.extend(["--hidden-import", mod])
    for meta in dash_meta:
        dash_cmd.extend(["--copy-metadata", meta])

    dash_cmd.extend([
        "--add-data",
        f"{root / 'streamlit_app.py'};.",
        "--add-data",
        f"{root / 'app_pages'};app_pages",
        "--add-data",
        f"{root / 'agent'};agent",
        "--add-data",
        f"{root / 'mcp_servers'};mcp_servers",
        "--add-data",
        f"{root / '.streamlit'};.streamlit",
        str(root / "companion" / "dashboard_launcher.py"),
    ])
    print("Building BandwidthInspectorDashboard.exe ...")
    subprocess.run(dash_cmd, check=True)

    # 4. One-click Zero-Install Portable Launcher
    port_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--console",
        "--name",
        "BandwidthInspectorPortable",
        "--distpath",
        str(dist_dir),
        "--hidden-import",
        "httpx",
        "--hidden-import",
        "httpcore",
        "--hidden-import",
        "h11",
        "--hidden-import",
        "anyio",
        str(root / "companion" / "portable_launcher.py"),
    ]
    print("Building BandwidthInspectorPortable.exe ...")
    subprocess.run(port_cmd, check=True)
    print("All standalone executables built in:", dist_dir)


if __name__ == "__main__":
    main()
