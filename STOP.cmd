@echo off
rem Closes the Pitwall that START.cmd opened, and nothing else.
call "%~dp0scripts\pitwall.cmd" stop %*
exit /b %errorlevel%
