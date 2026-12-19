@echo off
cd /d "%~dp0"
set "PYTHONUTF8=1"
".venv\hibrida\Scripts\python.exe" -u -m app.demo worker
if errorlevel 1 pause
