@echo off
setlocal enabledelayedexpansion
title Sakthi Sugars AI Assistant - Master Launcher

echo ====================================================================
echo        SAKTHI SUGARS LIMITED - AI ASSISTANT LAUNCHER (WINDOWS)
echo ====================================================================
echo.

REM 1. Resolve Project Root
cd /d "%~dp0"
set "ROOT_DIR=%CD%"

if exist "backend\main.py" (
    set "PROJECT_ROOT=%ROOT_DIR%"
) else (
    cd /d "%~dp0..\..\.."
    if exist "backend\main.py" (
        set "PROJECT_ROOT=%CD%"
    ) else (
        echo [ERROR] Could not locate Sakthi Sugars project directory!
        echo Please run this script from the project root.
        pause
        exit /b 1
    )
)

set "BACKEND_DIR=%PROJECT_ROOT%\backend"
set "FRONTEND_DIR=%PROJECT_ROOT%\frontend"
set "VENV_ACTIVATE=%BACKEND_DIR%\.venv\Scripts\activate.bat"
set "VENV_PYTHON=%BACKEND_DIR%\.venv\Scripts\python.exe"

REM 2. Verify Backend Virtual Environment
echo [1/5] Checking Python Virtual Environment...
if not exist "%VENV_ACTIVATE%" (
    echo.
    echo [ERROR] Virtual environment not found at: %BACKEND_DIR%\.venv
    echo.
    echo Please create the virtual environment first:
    echo   1. cd "%BACKEND_DIR%"
    echo   2. python -m venv .venv
    echo   3. .venv\Scripts\activate
    echo   4. pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)
echo [OK] Python virtual environment verified.

REM 3. Verify Backend .env Configuration
echo [2/5] Checking Backend Environment Configuration...
if not exist "%BACKEND_DIR%\.env" (
    echo.
    echo [ERROR] Configuration file missing: %BACKEND_DIR%\.env
    echo.
    echo Please initialize your .env file:
    echo   copy "%BACKEND_DIR%\.env.example" "%BACKEND_DIR%\.env"
    echo   and configure your database and LLM credentials.
    echo.
    pause
    exit /b 1
)
echo [OK] Backend .env file present.

REM 4. Verify Frontend Dependencies
echo [3/5] Checking Frontend Dependencies...
if not exist "%FRONTEND_DIR%\node_modules" (
    echo.
    echo [ERROR] frontend\node_modules is missing!
    echo.
    echo Please install Node packages first:
    echo   1. cd "%FRONTEND_DIR%"
    echo   2. npm install
    echo.
    pause
    exit /b 1
)
echo [OK] Frontend node_modules verified.

REM 5. Port Availability Notice
echo [4/5] Checking Server Ports...
netstat -ano | findstr :8002 | findstr LISTENING >nul 2>nul
if %errorlevel% equ 0 (
    echo [WARNING] Port 8002 is already in use! A backend instance may already be running.
)

netstat -ano | findstr :5716 | findstr LISTENING >nul 2>nul
if %errorlevel% equ 0 (
    echo [WARNING] Port 5716 is already in use! A frontend instance may already be running.
)

echo.
echo ====================================================================
echo [5/5] Starting Sakthi Sugars AI Assistant Services...
echo ====================================================================
echo.

REM Launch FastAPI Backend in a Dedicated Terminal Window
echo [LAUNCH] Starting FastAPI Backend on http://localhost:8002 ...
start "Sakthi Sugars Backend (FastAPI :8002)" cmd /k "title Sakthi Sugars Backend :8002 && cd /d "%BACKEND_DIR%" && call .venv\Scripts\activate && echo Starting Uvicorn... && uvicorn main:app --reload --host 0.0.0.0 --port 8002"

REM Wait 2 seconds for backend socket binding
timeout /t 2 /nobreak >nul

REM Launch Vite Frontend in a Dedicated Terminal Window
echo [LAUNCH] Starting Vite Frontend on http://localhost:5716 ...
start "Sakthi Sugars Frontend (Vite :5716)" cmd /k "title Sakthi Sugars Frontend :5716 && cd /d "%FRONTEND_DIR%" && echo Starting Vite Dev Server... && npm run dev"

REM Wait 3 seconds and open the web browser
timeout /t 3 /nobreak >nul
echo [LAUNCH] Opening Web Browser to http://localhost:5716 ...
start http://localhost:5716

echo.
echo ====================================================================
echo  APPLICATION SUCCESSFULLY LAUNCHED!
echo ====================================================================
echo  - Frontend Web App : http://localhost:5716
echo  - Backend REST API : http://localhost:8002
echo  - Swagger API Docs : http://localhost:8002/docs
echo.
echo  Keep the opened Backend and Frontend command prompt windows running.
echo  To shut down, simply close both opened windows or press Ctrl+C in each.
echo ====================================================================
echo.
pause
