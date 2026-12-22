@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.cmd first.
  pause
  exit /b 1
)
start "" /b cmd /c "timeout /t 6 >nul & start http://127.0.0.1:8765/"
echo Pitwall opens at http://127.0.0.1:8765/   Close this window to stop it.
".venv\Scripts\python.exe" -m pitwall.api
pause
