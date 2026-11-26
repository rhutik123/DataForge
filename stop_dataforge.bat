@echo off
title Stop DataForge
cd /d "%~dp0"

echo Requesting graceful shutdown of DataForge...
if not exist "logs" mkdir logs
echo shutdown > logs\shutdown.flag

echo Waiting for DataForge processes to exit cleanly...
ping -n 5 127.0.0.1 >nul

if exist "logs\worker.pid" (
    set /p WPID=<logs\worker.pid
    taskkill /PID %WPID% /T /F >nul 2>&1
    del /f /q logs\worker.pid >nul 2>&1
)

if exist "logs\server.pid" (
    set /p SPID=<logs\server.pid
    taskkill /PID %SPID% /T /F >nul 2>&1
    del /f /q logs\server.pid >nul 2>&1
)

if exist "logs\worker_heartbeat.json" del /f /q logs\worker_heartbeat.json >nul 2>&1
if exist "logs\shutdown.flag" del /f /q logs\shutdown.flag >nul 2>&1

echo DataForge has been stopped.
