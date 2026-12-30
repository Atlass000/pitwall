@echo off
rem Builds the release ZIP with checksums and checks that it holds no private data.
call "%~dp0scripts\pitwall.cmd" release %*
exit /b %errorlevel%
