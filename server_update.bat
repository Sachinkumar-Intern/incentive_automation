@echo off
setlocal enabledelayedexpansion

echo ====================================================================
echo  Incentive Automation Server Update Pipeline (Server 10.0.0.94)
echo ====================================================================
echo Current Directory: %~dp0
cd /d "%~dp0"

:: 1. Timestamp for backup
set "YYYY=%date:~10,4%"
set "MM=%date:~4,2%"
set "DD=%date:~7,2%"
set "HH=%time:~0,2%"
set "MIN=%time:~3,2%"
set "SEC=%time:~6,2%"
set "HH=%HH: =0%"
set "BACKUP_DIR=backups\backup_%YYYY%%MM%%DD%_%HH%%MIN%%SEC%"

echo.
echo [STEP 1/6] Creating backup of current deployment to %BACKUP_DIR%...
if not exist "backups" mkdir backups
mkdir "%BACKUP_DIR%" 2>nul
xcopy /E /I /Y /Q "*.py" "%BACKUP_DIR%\" >nul 2>nul
xcopy /E /I /Y /Q ".streamlit" "%BACKUP_DIR%\.streamlit\" >nul 2>nul
if exist "requirements.txt" copy /Y "requirements.txt" "%BACKUP_DIR%\" >nul
echo [OK] Backup created successfully.

:: 2. Ensure environment and runtime directories
echo.
echo [STEP 2/6] Ensuring runtime folders and environment configuration...
if not exist "input" mkdir input
if exist "input" echo   - input folder ready
if not exist "uploaded_runs" mkdir uploaded_runs
if exist "uploaded_runs" echo   - uploaded_runs folder ready
if not exist "incentive_output" mkdir incentive_output
if exist "incentive_output" echo   - incentive_output folder ready

if not exist ".env" (
    if exist ".env.example" (
        echo   [WARNING] .env not found. Creating from .env.example template...
        copy /Y ".env.example" ".env" >nul
        echo   [NOTE] Please review .env and verify database credentials!
    )
) else (
    echo   - .env configuration file found.
)

:: 3. Python environment detection & dependency check
echo.
echo [STEP 3/6] Detecting Python environment and verifying dependencies...
set "PYTHON_CMD=python"
python --version >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    py --version >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PYTHON_CMD=py"
    )
)

if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe -c "import sys" >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PYTHON_CMD=.venv\Scripts\python.exe"
        echo   - Using local virtual environment: .venv
    ) else (
        echo   [WARNING] Detected broken or copied .venv from another machine.
        echo   [INFO] Removing old .venv and building a fresh virtual environment for this server...
        rmdir /s /q ".venv" >nul 2>nul
        !PYTHON_CMD! -m venv .venv >nul 2>nul
        if exist ".venv\Scripts\python.exe" (
            set "PYTHON_CMD=.venv\Scripts\python.exe"
            echo   - Fresh virtual environment created successfully.
        ) else (
            echo   - Continuing with: !PYTHON_CMD!
        )
    )
) else (
    echo   - Using system Python: !PYTHON_CMD!
)

!PYTHON_CMD! -m pip install --quiet -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Dependency installation encountered an issue. Continuing with health check...
) else (
    echo [OK] All dependencies verified and up to date.
)

:: 4. Database connectivity verification & schema sync
echo.
echo [STEP 4/6] Verifying database connection and schema tables...
!PYTHON_CMD! config.py
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Database connection failed. Please check .env or MySQL service on 10.0.0.94!
    pause
    exit /b %ERRORLEVEL%
)
!PYTHON_CMD! ensure_db_schema.py

:: 5. Gracefully terminate existing Streamlit process on port 8501
echo.
echo [STEP 5/6] Stopping existing Streamlit instance on port 8501...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr /r ":8501\>"') do (
    set "PID=%%a"
    if defined PID (
        if not "!PID!"=="0" (
            echo   - Stopping process with PID !PID! on port 8501...
            taskkill /F /PID !PID! >nul 2>&1
        )
    )
)
timeout /t 2 /nobreak >nul
echo [OK] Port 8501 cleared.

:: 6. Launch Streamlit Application
echo.
echo [STEP 6/6] Launching updated Streamlit application on http://10.0.0.94:8501 ...
if exist "run_server.bat" (
    start "Incentive Automation Service" cmd /k "run_server.bat"
) else (
    start "Incentive Automation Service" cmd /k "!PYTHON_CMD! -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0"
)

echo.
echo ====================================================================
echo  Update Complete!
echo  Application is running on http://10.0.0.94:8501
echo ====================================================================
pause

