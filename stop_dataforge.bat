@echo off
title Stop DataForge
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    .\.venv\Scripts\python.exe stop_dataforge.py
) else (
    python stop_dataforge.py
)
