@echo off
title Bandwidth Inspector - Local Companion (Administrator ETW Mode)
echo Requesting Administrator elevation for Windows ETW Per-Application Bandwidth Monitoring...
powershell -NoProfile -Command "Start-Process -FilePath '%~dp0launch_companion.bat' -Verb RunAs"
