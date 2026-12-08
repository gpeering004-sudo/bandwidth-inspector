# Bandwidth Inspector One-Time Windows Installer (Requires Administrator)
param(
    [string]$InstallDir = "$env:ProgramFiles\Bandwidth Inspector"
)

$ErrorActionPreference = "Stop"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "Please run Install_Bandwidth_Inspector.bat as Administrator."
    exit 1
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $RepoRoot "dist"
$ServiceExe = Join-Path $DistDir "BandwidthInspectorService.exe"
$TrayExe = Join-Path $DistDir "BandwidthInspectorTray.exe"
$DashExe = Join-Path $DistDir "BandwidthInspectorDashboard.exe"

if (-not ((Test-Path $ServiceExe) -and (Test-Path $TrayExe) -and (Test-Path $DashExe))) {
    Write-Error "Standalone executables not found in dist\. Run 'python installer\build_standalone.py' first."
    exit 1
}

function Invoke-Rollback {
    Write-Warning "Installation failed; rolling back changes..."
    Stop-Service -Name "BandwidthInspectorService" -Force -ErrorAction SilentlyContinue
    sc.exe delete BandwidthInspectorService | Out-Null
    Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "BandwidthInspectorTray" -ErrorAction SilentlyContinue
    Remove-Item -Path "$env:USERPROFILE\Desktop\Bandwidth Inspector.lnk" -Force -ErrorAction SilentlyContinue
    if (Test-Path $InstallDir) {
        Remove-Item -Path $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

try {
    Write-Host "Installing Bandwidth Inspector to $InstallDir ..."
    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

    # Restrict Program Files install directory ACLs
    icacls $InstallDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" /grant:r "*S-1-5-32-544:(OI)(CI)F" /grant:r "*S-1-5-32-545:(OI)(CI)RX" | Out-Null

    Copy-Item $ServiceExe -Destination $InstallDir -Force
    Copy-Item $TrayExe -Destination $InstallDir -Force
    Copy-Item $DashExe -Destination $InstallDir -Force
    $ServiceBin = "`"$InstallDir\BandwidthInspectorService.exe`""
    $TrayTarget = "`"$InstallDir\BandwidthInspectorTray.exe`""

    # Restrict ProgramData directory: SYSTEM & Admins Full, CurrentUser Read & Execute ONLY (no Modify)
    $DataDir = Join-Path $env:ProgramData "BandwidthInspector"
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    $CurrentUser = $env:USERNAME
    icacls $DataDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" /grant:r "*S-1-5-32-544:(OI)(CI)F" /grant:r "${CurrentUser}:(OI)(CI)RX" | Out-Null

    # Remove existing service if reinstalling
    $existingSvc = Get-Service -Name "BandwidthInspectorService" -ErrorAction SilentlyContinue
    if ($existingSvc) {
        Stop-Service -Name "BandwidthInspectorService" -Force -ErrorAction SilentlyContinue
        sc.exe delete BandwidthInspectorService | Out-Null
        Start-Sleep -Seconds 2
    }

    # Register Windows Service with delayed auto-start and automatic failure recovery
    sc.exe create BandwidthInspectorService binPath= $ServiceBin start= delayed-auto DisplayName= "Bandwidth Inspector Telemetry Service" | Out-Null
    sc.exe description BandwidthInspectorService "Lightweight privacy-first Windows network telemetry service (psutil and consent-gated ETW)." | Out-Null
    sc.exe failure BandwidthInspectorService reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null

    Start-Service -Name "BandwidthInspectorService"
    Start-Sleep -Seconds 2

    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -TimeoutSec 5
    if ($health.status -ne "ok") {
        throw "Service health check failed."
    }

    # Register unprivileged user Tray auto-start
    $RunKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
    Set-ItemProperty -Path $RunKey -Name "BandwidthInspectorTray" -Value $TrayTarget

    # Create Desktop shortcut for one-click tray/dashboard launch
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut("$env:USERPROFILE\Desktop\Bandwidth Inspector.lnk")
    $Shortcut.TargetPath = "$InstallDir\BandwidthInspectorTray.exe"
    $Shortcut.WorkingDirectory = $InstallDir
    $Shortcut.Description = "Bandwidth Inspector - Know What's Eating Your Internet."
    $Shortcut.Save()

    Write-Host "Service Health:" ($health | ConvertTo-Json -Compress)
    Start-Process "$InstallDir\BandwidthInspectorTray.exe"
    Write-Host "Bandwidth Inspector installed successfully!"
} catch {
    Write-Error $_
    Invoke-Rollback
    exit 1
}
