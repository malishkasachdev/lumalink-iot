@echo off
REM ==============================================================================
REM LUMINA-VISION // Smart Cane Caregiver Hub Launcher (Windows)
REM ==============================================================================

cd /d "%~dp0"

echo ==========================================================
echo   LUMINA-VISION // Assistive Cane Dashboard Launcher
echo ==========================================================

if not exist "venv\Scripts\python.exe" (
    echo Creating Python virtual environment in .\venv...
    where py >nul 2>nul
    if %errorlevel%==0 (
        py -3 -m venv venv
    ) else (
        python -m venv venv
    )
    if %errorlevel% neq 0 (
        echo ERROR: Python 3 is required. Install Python from python.org and check "Add Python to PATH".
        pause
        exit /b 1
    )
    venv\Scripts\python.exe -m pip install --upgrade pip
    venv\Scripts\pip.exe install -r backend\requirements.txt
)

echo Starting LUMINA Backend Server...
start "" /b cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:5050"
venv\Scripts\python.exe backend\app.py
