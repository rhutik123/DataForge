@echo off
title DataForge Dev Launcher
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First-time setup required. Running setup_dataforge.bat...
    call setup_dataforge.bat
    if errorlevel 1 exit /b 1
)

.\.venv\Scripts\python.exe launch_dataforge.py --dev
if errorlevel 1 (
    echo.
    echo DataForge Dev Launcher exited with an error.
    pause
)
