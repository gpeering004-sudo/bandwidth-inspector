"""Optional Fetch MCP Server for Bandwidth Inspector.

Requires explicit user_consent=True and blocks private/loopback SSRF targets.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("bandwidth-fetch")


def _is_public_http_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(parsed.hostname))
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)
    except OSError:
        return False


@mcp.tool()
def fetch_url_headers(url: str, user_consent: bool = False) -> dict[str, object]:
    """Fetch HTTP response headers for a public URL (requires user_consent=True)."""
    if not user_consent:
        return {"status": "consent_required", "message": "External fetch requires explicit user consent."}
    if not _is_public_http_url(url):
        return {"status": "blocked", "message": "Only public HTTP/HTTPS URLs are permitted."}

    with httpx.Client(timeout=5.0, follow_redirects=True) as client:
        resp = client.head(url)
        return {
            "status": "ok",
            "url": str(resp.url),
            "status_code": resp.status_code,
            "content_type": resp.headers.get("content-type"),
            "content_length": resp.headers.get("content-length"),
        }


if __name__ == "__main__":
    mcp.run()
