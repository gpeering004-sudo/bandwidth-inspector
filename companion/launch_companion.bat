@echo off
title Bandwidth Inspector - Local Windows Companion
echo Starting Bandwidth Inspector Local Companion on http://127.0.0.1:8765 ...
cd /d "%~dp0\.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m uvicorn companion.server:app --host 127.0.0.1 --port 8765
) else (
    python -m uvicorn companion.server:app --host 127.0.0.1 --port 8765
)
pause
