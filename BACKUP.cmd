@echo off
rem Copies data and models into local\backups and checks the copy. BACKUP.cmd restore FILE brings one back.
call "%~dp0scripts\pitwall.cmd" backup %*
exit /b %errorlevel%
