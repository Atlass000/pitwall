@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pitwall.collector --dry-run || goto end
choice /m "Download these now"
if errorlevel 2 goto end
".venv\Scripts\python.exe" -m pitwall.collector
:end
pause
