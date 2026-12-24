@echo off
rem Measures the answer times and the memory of the server.
call "%~dp0scripts\pitwall.cmd" bench %*
exit /b %errorlevel%
