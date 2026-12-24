@echo off
rem Installs Pitwall into this folder. Run it again after a stop, it goes on where it was.
call "%~dp0scripts\pitwall.cmd" setup %*
exit /b %errorlevel%
