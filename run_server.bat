@echo off
setlocal enabledelayedexpansion

echo ====================================================================
echo  Starting Incentive Automation Server on 10.0.0.94:8501
echo ====================================================================
cd /d "%~dp0"

:: 1. Detect Python command
set "PYTHON_CMD=python"
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_CMD=.venv\Scripts\python.exe"
    echo Using virtual environment: .venv
) else (
    python --version >nul 2>nul
    if !ERRORLEVEL! NEQ 0 (
        py --version >nul 2>nul
        if !ERRORLEVEL! EQU 0 set "PYTHON_CMD=py"
    )
    echo Using Python: !PYTHON_CMD!
)

:: 2. Ensure required directories exist
if not exist "input" mkdir input
if not exist "uploaded_runs" mkdir uploaded_runs
if not exist "incentive_output" mkdir incentive_output

:: 3. Ensure database schema
!PYTHON_CMD! ensure_db_schema.py >nul 2>nul

echo.
echo Launching Streamlit dashboard...
echo Access URL: http://10.0.0.94:8501 (or http://localhost:8501)
echo.

:run_loop
!PYTHON_CMD! -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true

:: If Streamlit crashes or stops, wait 5 seconds and auto-restart (production resiliency)
echo.
echo [NOTICE] Streamlit process exited at %date% %time%.
echo Restarting in 5 seconds... Press Ctrl+C to stop permanently.
timeout /t 5 >nul
goto run_loop
