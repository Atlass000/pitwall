@echo off
rem Trains a race network on this computer, as an experiment. It goes on after a stop. The dashboard keeps its own model.
call "%~dp0scripts\pitwall.cmd" train %*
exit /b %errorlevel%
