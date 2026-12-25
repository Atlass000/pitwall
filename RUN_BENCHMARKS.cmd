@echo off
rem Measures the answer times and memory of the server, then the processor and graphics card.
call "%~dp0scripts\pitwall.cmd" bench %*
exit /b %errorlevel%
