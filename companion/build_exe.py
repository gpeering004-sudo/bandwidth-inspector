"""Build a standalone Windows executable (.exe) for the Local Companion using PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    entry = root / "companion" / "server.py"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--name",
        "BandwidthInspectorCompanion",
        "--distpath",
        str(root / "dist"),
        str(entry),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
