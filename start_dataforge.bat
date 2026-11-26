@echo off
title DataForge Launcher
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo First-time setup required. Running setup_dataforge.bat...
    call setup_dataforge.bat
    if errorlevel 1 exit /b 1
)

.\.venv\Scripts\python.exe launch_dataforge.py
if errorlevel 1 (
    echo.
    echo DataForge exited with an error.
    pause
)
