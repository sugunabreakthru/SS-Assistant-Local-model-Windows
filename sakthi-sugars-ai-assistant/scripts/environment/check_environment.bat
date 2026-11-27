@echo off
setlocal enabledelayedexpansion
title Sakthi Sugars AI Assistant - Environment Check

echo ====================================================================
echo  Sakthi Sugars AI Assistant - Cross-Platform Environment Audit
echo ====================================================================

REM Navigate to script directory
cd /d "%~dp0"

REM Determine Python executable
set "PYTHON_EXE="
if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=backend\.venv\Scripts\python.exe"
) else if exist "sakthi-sugars-ai-assistant\backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=sakthi-sugars-ai-assistant\backend\.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul
    if %errorlevel% equ 0 (
        set "PYTHON_EXE=python"
    )
)

if "%PYTHON_EXE%"=="" (
    echo [ERROR] Python 3.11+ is not found on your system!
    echo Please install Python 3.11 from https://www.python.org/downloads/
    echo or create the virtual environment in backend\.venv
    echo.
    pause
    exit /b 1
)

REM Run Environment Validation
echo [INFO] Running environment diagnostics using: %PYTHON_EXE%
echo.

if exist "check_environment.py" (
    "%PYTHON_EXE%" check_environment.py
) else if exist "sakthi-sugars-ai-assistant\check_environment.py" (
    "%PYTHON_EXE%" sakthi-sugars-ai-assistant\check_environment.py
) else (
    echo [ERROR] check_environment.py not found in the current directory!
)

echo.
echo ====================================================================
echo  Audit complete. Press any key to close this window.
echo ====================================================================
pause >nul
