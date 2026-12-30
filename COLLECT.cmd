@echo off
rem The earlier name of UPDATE_DATA.cmd.
call "%~dp0scripts\pitwall.cmd" update %*
exit /b %errorlevel%
