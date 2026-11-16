<#
.SYNOPSIS
    Remote Sync / Deployment script for Server 10.0.0.94.
.DESCRIPTION
    Synchronizes updated files from this local development directory to the remote server
    path, or transfers the deployment zip package.
.PARAMETER DestinationPath
    The UNC path or remote mapped drive (e.g. "\\10.0.0.94\IncentiveApp" or "\\10.0.0.94\c$\incentive_automation").
.PARAMETER DryRun
    If set, only shows what would be copied without making actual changes.
#>

param(
    [string]$DestinationPath = "\\10.0.0.94\c$\incentive_automation",
    [switch]$DryRun = $false
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "Incentive Automation - Remote Sync to 10.0.0.94" -ForegroundColor Cyan
Write-Host "Source:      $ProjectRoot" -ForegroundColor Gray
Write-Host "Destination: $DestinationPath" -ForegroundColor Yellow
if ($DryRun) {
    Write-Host "MODE: DRY RUN (No files will be modified)" -ForegroundColor Magenta
}
Write-Host "========================================================" -ForegroundColor Cyan

# Test connectivity to server
Write-Host "Checking network connectivity to 10.0.0.94..." -ForegroundColor Gray
if (-not (Test-Connection -ComputerName 10.0.0.94 -Count 1 -Quiet)) {
    Write-Error "Server 10.0.0.94 is unreachable on the network. Check connection and retry."
}
Write-Host "Server 10.0.0.94 is ONLINE." -ForegroundColor Green

# Check if destination path is accessible
if (-not (Test-Path $DestinationPath)) {
    Write-Host ""
    Write-Host "[WARNING] Destination path '$DestinationPath' is not directly accessible." -ForegroundColor Yellow
    Write-Host "This usually means credentials are required to connect to the Windows share." -ForegroundColor Yellow
    Write-Host "You can authenticate by running in PowerShell:" -ForegroundColor Cyan
    Write-Host "   net use $DestinationPath /user:<SERVER_USERNAME>" -ForegroundColor White
    Write-Host ""
    Write-Host "Alternative: Use 'package_for_server.bat' to create a zip package and copy it via RDP or USB." -ForegroundColor Cyan
    
    $choice = Read-Host "Would you like to build a deployment zip package instead? (Y/N)"
    if ($choice -match "^[yY]") {
        & "$PSScriptRoot\package_for_server.ps1"
    }
    exit 0
}

# Exclude list for Robocopy
$ExclDirs = @(".venv", ".git", "__pycache__", "deploy_packages", "backups", "scratch", "input", "uploaded_runs", "incentive_output")
$ExclFiles = @(".env", "*.log", "*.tmp")

$RoboArgs = @(
    $ProjectRoot,
    $DestinationPath,
    "/MIR",             # Mirror directory tree (excludes below are protected)
    "/XD"
) + $ExclDirs + @(
    "/XF"
) + $ExclFiles + @(
    "/R:2",             # Retry 2 times on locked files
    "/W:3",             # Wait 3 seconds between retries
    "/NP",              # Don't display progress percentage
    "/MT:4"             # Multi-threaded copy
)

if ($DryRun) {
    $RoboArgs += "/L"   # List only
}

Write-Host "Starting Robocopy synchronization..." -ForegroundColor Green
& robocopy.exe @RoboArgs

$exitCode = $LASTEXITCODE
if ($exitCode -lt 8) {
    Write-Host ""
    Write-Host "Synchronization completed successfully (Exit code: $exitCode)." -ForegroundColor Green
    Write-Host "On server 10.0.0.94, run 'server_update.bat' to finish the update and reload Streamlit." -ForegroundColor Cyan
} else {
    Write-Error "Robocopy encountered errors (Exit code: $exitCode)."
}

