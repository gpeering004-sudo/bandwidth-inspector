@echo off
title Bandwidth Inspector - Installer
echo Requesting Administrator approval for one-time Windows Service installation...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%~dp0install.ps1\"' -Verb RunAs -Wait"
pause
