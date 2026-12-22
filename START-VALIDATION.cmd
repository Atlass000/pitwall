@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
set "NUMEXPR_NUM_THREADS=1"
if exist ".validation-env\Scripts\python.exe" (
  ".validation-env\Scripts\python.exe" validation.py
  goto end
)
py -3.12 -V >nul 2>&1
if not errorlevel 1 (
  py -3.12 validation.py
  goto end
)
py -3.13 -V >nul 2>&1
if not errorlevel 1 (
  py -3.13 validation.py
  goto end
)
python -V >nul 2>&1
if not errorlevel 1 (
  python validation.py
  goto end
)
echo Install Python 3.12 from python.org with the launcher and run this file again.
:end
pause
endlocal
