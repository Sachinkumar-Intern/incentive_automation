@echo off
setlocal enabledelayedexpansion

echo ====================================================================
echo  Starting Incentive Automation Server on 10.0.0.94:8501
echo ====================================================================
cd /d "%~dp0"

:: Activate virtual environment if present
if exist ".venv\Scripts\activate.bat" (
    echo Activating virtual environment .venv...
    call .venv\Scripts\activate.bat
)

:: Ensure required directories exist
if not exist "input" mkdir input
if not exist "uploaded_runs" mkdir uploaded_runs
if not exist "incentive_output" mkdir incentive_output

:: Quick database check before starting
python config.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [WARNING] Database connection check failed! Starting Streamlit anyway...
)

echo.
echo Launching Streamlit dashboard...
echo Access URL: http://10.0.0.94:8501 (or http://localhost:8501)
echo.

:run_loop
python -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true

:: If Streamlit crashes or stops, wait 5 seconds and auto-restart (production resiliency)
echo.
echo [NOTICE] Streamlit process exited at %date% %time%.
echo Restarting in 5 seconds... Press Ctrl+C to stop permanently.
timeout /t 5 >nul
goto run_loop

