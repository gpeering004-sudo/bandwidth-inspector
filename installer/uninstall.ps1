# Bandwidth Inspector Clean Uninstaller (Requires Administrator)
param(
    [string]$InstallDir = "$env:ProgramFiles\Bandwidth Inspector",
    [switch]$RemoveData
)

$ErrorActionPreference = "SilentlyContinue"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "Please run Uninstall_Bandwidth_Inspector.bat as Administrator."
    exit 1
}

Write-Host "Stopping Bandwidth Inspector Tray, Dashboard, and Service..."
Get-Process -Name "BandwidthInspectorTray" -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process -Name "BandwidthInspectorDashboard" -ErrorAction SilentlyContinue | Stop-Process -Force

$svc = Get-Service -Name "BandwidthInspectorService" -ErrorAction SilentlyContinue
if ($svc) {
    Stop-Service -Name "BandwidthInspectorService" -Force
    sc.exe delete BandwidthInspectorService | Out-Null
    Start-Sleep -Seconds 2
}

Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "BandwidthInspectorTray" -ErrorAction SilentlyContinue
Remove-Item -Path "$env:USERPROFILE\Desktop\Bandwidth Inspector.lnk" -Force -ErrorAction SilentlyContinue

if (Test-Path $InstallDir) {
    Remove-Item -Path $InstallDir -Recurse -Force
}

if ($RemoveData) {
    $DataDir = Join-Path $env:ProgramData "BandwidthInspector"
    if (Test-Path $DataDir) {
        Remove-Item -Path $DataDir -Recurse -Force
    }
}

Write-Host "Bandwidth Inspector uninstalled cleanly."
