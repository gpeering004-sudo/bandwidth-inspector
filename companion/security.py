"""Localhost API authentication, restricted token ACLs, and persisted ETW consent."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from pathlib import Path
from typing import Any

from fastapi import Header, HTTPException

DEFAULT_PROGRAM_DATA_DIR = Path(os.getenv("ProgramData", r"C:\ProgramData")) / "BandwidthInspector"


def get_runtime_dir() -> Path:
    custom = os.getenv("BI_RUNTIME_DIR")
    d = Path(custom) if custom else DEFAULT_PROGRAM_DATA_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_token_path() -> Path:
    custom = os.getenv("BI_TOKEN_PATH")
    if custom:
        p = Path(custom)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return get_runtime_dir() / "companion.token"


def get_consent_path() -> Path:
    custom = os.getenv("BI_CONSENT_PATH")
    if custom:
        p = Path(custom)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return get_runtime_dir() / "etw_consent.json"


def _restrict_windows_acl(path: Path, allow_user_write: bool = False) -> None:
    """Restrict file ACLs on Windows to SYSTEM, Administrators, and current user."""
    if os.name != "nt":
        return
    try:
        user = os.getenv("USERNAME", "")
        grants = ["*S-1-5-18:F", "*S-1-5-32-544:F"]  # SYSTEM, Administrators
        if user:
            perm = "M" if allow_user_write else "R"
            grants.append(f"{user}:{perm}")
        cmd = ["icacls", str(path), "/inheritance:r"]
        for g in grants:
            cmd.extend(["/grant:r", g])
        subprocess.run(cmd, capture_output=True, check=False)
    except Exception:
        pass


def ensure_companion_token() -> str:
    """Load or generate a 256-bit localhost API token with restricted file permissions."""
    token_path = get_token_path()
    if token_path.exists():
        tok = token_path.read_text(encoding="utf-8").strip()
        if len(tok) >= 32:
            return tok
    tok = secrets.token_urlsafe(32)
    token_path.write_text(tok, encoding="utf-8")
    _restrict_windows_acl(token_path)
    return tok


def load_companion_token() -> str | None:
    token_path = get_token_path()
    if token_path.exists():
        tok = token_path.read_text(encoding="utf-8").strip()
        return tok if tok else None
    return None


def verify_companion_token(
    x_bi_token: str | None = Header(default=None, alias="X-BI-Token"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """FastAPI dependency enforcing localhost bearer/header token authentication."""
    expected = ensure_companion_token()
    provided = x_bi_token
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Unauthorized: valid X-BI-Token or Bearer token required.")
    return provided


def get_persisted_etw_consent() -> dict[str, Any]:
    path = get_consent_path()
    if not path.exists():
        return {"consented": False, "updated_at": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"consented": bool(data.get("consented", False)), "updated_at": data.get("updated_at")}
    except Exception:
        return {"consented": False, "updated_at": None}


def set_persisted_etw_consent(consented: bool) -> dict[str, Any]:
    import ctypes

    path = get_consent_path()
    payload = {"consented": bool(consented), "updated_at": time.time()}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    is_admin = bool(os.name == "nt" and ctypes.windll.shell32.IsUserAnAdmin())
    _restrict_windows_acl(path, allow_user_write=not is_admin)
    return payload
