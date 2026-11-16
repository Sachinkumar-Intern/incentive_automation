@echo off
setlocal enabledelayedexpansion
title Incentive Automation - Public URL Generator (Cloudflare Tunnel)

cd /d "%~dp0"

echo ====================================================================
echo  Incentive Automation - Public Internet URL Sharing
echo ====================================================================
echo.
echo This tool lets users on OTHER NETWORKS (home, mobile, remote offices)
echo access your Incentive Automation application via a secure public HTTPS URL.
echo.

if not exist "cloudflared.exe" (
    echo [*] Downloading Cloudflare Tunnel (cloudflared.exe)...
    curl.exe -L -o cloudflared.exe https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
    if not exist "cloudflared.exe" (
        echo.
        echo [ERROR] Could not download cloudflared.exe automatically.
        echo Please download it from:
        echo https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
        echo and place cloudflared.exe in this folder.
        echo.
        pause
        exit /b 1
    )
    echo [OK] cloudflared.exe downloaded.
)

echo.
echo [*] Launching Cloudflare Tunnel for http://localhost:8501...
echo [*] Once connected, look for the link ending in '.trycloudflare.com'.
echo [*] Anyone on ANY network can open that HTTPS URL in their web browser!
echo [*] Press Ctrl+C to stop the tunnel when done.
echo ====================================================================
echo.

cloudflared.exe tunnel --url http://localhost:8501

pause

