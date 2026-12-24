@echo off
rem Shows Windows, processor, memory, disk, graphics card, Python, packages, data and port. Changes nothing.
call "%~dp0scripts\pitwall.cmd" check %*
exit /b %errorlevel%
