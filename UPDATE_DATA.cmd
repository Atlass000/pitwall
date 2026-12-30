@echo off
rem Shows which race data is missing and how large it is, asks, then downloads it and rebuilds the database.
call "%~dp0scripts\pitwall.cmd" update %*
exit /b %errorlevel%
