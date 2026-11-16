@echo off
setlocal enabledelayedexpansion

echo ====================================================================
echo  Stopping Incentive Automation Server (Port 8501)
echo ====================================================================

set "FOUND=0"
for /f "tokens=5" %%a in ('netstat -aon ^| findstr /r ":8501\>"') do (
    set "PID=%%a"
    if defined PID (
        if not "!PID!"=="0" (
            echo Terminating process with PID !PID! listening on port 8501...
            taskkill /F /PID !PID! >nul 2>&1
            set "FOUND=1"
        )
    )
)

if "!FOUND!"=="1" (
    echo [OK] Streamlit server stopped successfully.
) else (
    echo [INFO] No active process found listening on port 8501.
)

pause

