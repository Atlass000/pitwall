@echo off
setlocal
cd /d "%~dp0"
set "PY="
for %%v in (3.13 3.12) do if not defined PY (py -%%v -V >nul 2>&1 && set "PY=py -%%v")
if not defined PY (python -V >nul 2>&1 && set "PY=python")
if not defined PY (
  echo Install Python 3.12 or 3.13 from python.org, then run this again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto failed
".venv\Scripts\python.exe" -m pip install -e ".[dev]" || goto failed
if not exist "local\store\pitwall.duckdb" (
  if exist "local\raw" (
    ".venv\Scripts\python.exe" -m pitwall.etl || goto failed
    ".venv\Scripts\python.exe" -m pitwall.publish || goto failed
  ) else (
    echo No race timing data found, so the live race pages stay empty. History, forecasts and engineering still work.
    echo To add it later, copy your "local" folder next to this file and run this again.
  )
)
if exist "local\store\pitwall.duckdb" ".venv\Scripts\python.exe" -m pitwall.publish --if-old || goto failed
if not exist "local\store\history.duckdb" ".venv\Scripts\python.exe" -m pitwall.history --download || goto failed
".venv\Scripts\python.exe" -m pytest -q || goto failed
echo.
echo Ready. Double-click START.cmd to open Pitwall.
pause
exit /b 0
:failed
echo.
echo Setup stopped. Copy the messages above when asking for help.
pause
exit /b 1
