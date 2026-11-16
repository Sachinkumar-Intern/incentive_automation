@echo off
setlocal enabledelayedexpansion
title Incentive Automation Dashboard

cd /d "%~dp0"

echo ====================================================================
echo  Starting Incentive Automation Dashboard
echo ====================================================================
echo.

:: Check for virtual environment
if exist ".venv\Scripts\activate.bat" (
    echo [*] Activating virtual environment (.venv)...
    call .venv\Scripts\activate.bat
) else (
    echo [*] Running with system Python environment...
)

:: Ensure required directories exist
if not exist "input" mkdir input
if not exist "uploaded_runs" mkdir uploaded_runs
if not exist "incentive_output" mkdir incentive_output

echo.
echo [*] Starting Streamlit server on 0.0.0.0:8501...
echo [*] Local URL:   http://localhost:8501
echo [*] Network URL: http://^<YOUR_LOCAL_IP^>:8501
echo [*] To stop the server, press Ctrl+C in this window.
echo.

:: Auto-open browser after 3 seconds
start "" cmd /c "timeout /t 3 >nul & start http://localhost:8501"

python -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless false

pause

