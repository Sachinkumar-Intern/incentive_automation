@echo off
setlocal
echo ========================================================
echo Building Deployment Package for Server 10.0.0.94
echo ========================================================
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\package_for_server.ps1"
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Packaging failed with error code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)
echo.
echo Package created in deploy_packages folder.
pause

