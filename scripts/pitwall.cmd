@echo off
rem Finds Python and runs one task of pitwall\launcher.py. All .cmd files in the main folder come here.
rem Usage: scripts\pitwall.cmd TASK [options]
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONUTF8=1"
set "CODE=1"
cd /d "%~dp0.."
if not %errorlevel%==0 goto folder

rem The project's own Python comes first. A moved or damaged .venv does not start, and then the installed Python is used.
if not exist ".venv\Scripts\python.exe" goto installed
".venv\Scripts\python.exe" -c "pass" >nul 2>&1
if not %errorlevel%==0 goto installed
".venv\Scripts\python.exe" -m pitwall.launcher %*
set "CODE=%errorlevel%"
goto end

:installed
py -3.13 -c "pass" >nul 2>&1
if not %errorlevel%==0 goto older
py -3.13 -m pitwall.launcher %*
set "CODE=%errorlevel%"
goto end

:older
py -3.12 -c "pass" >nul 2>&1
if not %errorlevel%==0 goto plain
py -3.12 -m pitwall.launcher %*
set "CODE=%errorlevel%"
goto end

:plain
python -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 12), (3, 13)))" >nul 2>&1
if not %errorlevel%==0 goto missing
python -m pitwall.launcher %*
set "CODE=%errorlevel%"
goto end

:folder
echo Bu klasor acilamadi. Pitwall klasorunu C: gibi yerel bir diske tasiyin.
echo This folder could not be opened. Move the Pitwall folder to a local disk such as C:
goto end

:missing
echo Python 3.12 veya 3.13 bulunamadi. python.org adresinden 64 bit surumu kurun, sonra bu dosyayi yeniden acin.
echo Python 3.12 or 3.13 was not found. Install the 64-bit version from python.org, then open this file again.

:end
rem A window opened by a double-click closes at the end, so it waits for a key. Such a window has the name of a .cmd file in the command line of cmd.exe.
if defined PITWALL_NO_PAUSE exit /b %CODE%
setlocal EnableDelayedExpansion
set "LINE=!cmdcmdline!"
if "!LINE:.cmd=!"=="!LINE!" exit /b %CODE%
pause
exit /b %CODE%
