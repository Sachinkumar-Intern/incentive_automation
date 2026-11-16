@echo off
setlocal enabledelayedexpansion
title Incentive Automation - Setup

cd /d "%~dp0"

echo ====================================================================
echo  Incentive Automation - One-Click Environment Setup
echo ====================================================================
echo.

:: 1. Check if Python is installed
python --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Python is not found on your system!
    echo Please install Python 3.10, 3.11, 3.12, or 3.13 from https://www.python.org/
    echo During installation, be sure to check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%i in ('python --version') do echo [OK] Found %%i

:: 2. Create Virtual Environment (.venv) if not already created
if not exist ".venv\Scripts\activate.bat" (
    echo.
    echo [*] Creating virtual environment (.venv)...
    python -m venv .venv
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] Failed to create virtual environment!
        pause
        exit /b 1
    )
    echo [OK] Virtual environment created successfully.
) else (
    echo [OK] Virtual environment .venv already exists.
)

:: 3. Activate Virtual Environment
call .venv\Scripts\activate.bat

:: 4. Upgrade pip and install all dependencies
echo.
echo [*] Installing all dependencies from requirements.txt...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Failed to install dependencies. Please check your internet connection.
    pause
    exit /b 1
)
echo [OK] All dependencies installed successfully.

:: 5. Create .env if not present
if not exist ".env" (
    if exist ".env.example" (
        copy .env.example .env >nul
        echo [OK] Created .env configuration file from template.
    )
)

:: 6. Create required project runtime directories
if not exist "input" mkdir input
if not exist "uploaded_runs" mkdir uploaded_runs
if not exist "incentive_output" mkdir incentive_output

echo.
echo ====================================================================
echo  Setup Completed Successfully!
echo ====================================================================
echo 1. Check database settings in .env (by default points to localhost:3306).
echo 2. If using local MySQL, import 'database_schema.sql' into MySQL.
echo 3. Double-click 'run.bat' to start the dashboard!
echo 4. Double-click 'start_public_url.bat' if you want a public URL for other networks.
echo ====================================================================
echo.
pause

