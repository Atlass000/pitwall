@echo off
rem Runs all tests.
call "%~dp0scripts\pitwall.cmd" test %*
exit /b %errorlevel%
