@echo off
rem Trains the models on this computer. The versions before are kept.
call "%~dp0scripts\pitwall.cmd" train %*
exit /b %errorlevel%
