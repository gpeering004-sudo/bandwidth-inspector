@echo off
title Bandwidth Inspector - Uninstaller
echo Requesting Administrator approval to uninstall Bandwidth Inspector Service...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0uninstall.ps1\"' -Verb RunAs -Wait"
pause
