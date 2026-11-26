@echo off
title DataForge Launcher
echo Starting DataForge Web Server and Background Generation Worker...

start "DataForge Web Server" cmd /k "cd /d %~dp0 && .venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000"
start "DataForge Generation Worker" cmd /k "cd /d %~dp0 && .venv\Scripts\python.exe manage.py run_generation_worker"

echo Both processes launched in separate windows.
echo Open http://127.0.0.1:8000/ in your browser.
