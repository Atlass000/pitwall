@echo off
rem Opens Pitwall in the browser.
call "%~dp0scripts\pitwall.cmd" start %*
exit /b %errorlevel%
