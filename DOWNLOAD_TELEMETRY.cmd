@echo off
rem Shows the size of the missing telemetry, asks, then downloads it. It can stop and go on later.
call "%~dp0scripts\pitwall.cmd" telemetry %*
exit /b %errorlevel%
