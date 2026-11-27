@echo off
echo ====================================================================
echo  Incentive Automation Server Status (Server 10.0.0.94)
echo ====================================================================
echo Checking port 8501...
netstat -aon | findstr /r ":8501\>"
if %ERRORLEVEL% EQU 0 (
    echo.
    echo [STATUS: ACTIVE] Streamlit server is running on port 8501.
    echo Dashboard URL: http://10.0.0.94:8501 (or http://localhost:8501)
) else (
    echo.
    echo [STATUS: STOPPED] No active server process found on port 8501.
    echo You can start it in background by double-clicking start_background.vbs
)
echo.
pause

