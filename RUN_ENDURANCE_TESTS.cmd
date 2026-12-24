@echo off
rem Tests races from 44 to 150 laps from end to end.
call "%~dp0scripts\pitwall.cmd" endurance %*
exit /b %errorlevel%
