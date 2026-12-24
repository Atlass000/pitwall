@echo off
rem Compares every downloaded file with its checksum. Changes nothing.
call "%~dp0scripts\pitwall.cmd" verify %*
exit /b %errorlevel%
