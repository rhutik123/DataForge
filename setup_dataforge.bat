@echo off
title DataForge — First-Time Setup
cd /d "%~dp0"

echo =========================================
echo   DataForge — First-Time Setup
echo =========================================

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment. Ensure Python 3 is installed and on PATH.
        pause
        exit /b 1
    )
)

echo Installing Python dependencies...
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install dependencies.
    pause
    exit /b 1
)

echo Creating required directories...
if not exist "logs" mkdir logs
if not exist "media\generated" mkdir media\generated
if not exist "media\uploads" mkdir media\uploads

echo Compiling Tailwind CSS v4 stylesheet...
.\.venv\Scripts\tailwindcss.exe -i .\generator\static\css\input.css -o .\generator\static\css\output.css --minify
if errorlevel 1 (
    echo WARNING: Tailwind CSS compilation returned an error. Using existing compiled CSS if present.
)

echo Running database migrations...
.\.venv\Scripts\python.exe manage.py migrate --noinput
if errorlevel 1 (
    echo ERROR: Database migration failed.
    pause
    exit /b 1
)

echo.
echo Setup complete! You can now start DataForge by double-clicking start_dataforge.bat.
pause
