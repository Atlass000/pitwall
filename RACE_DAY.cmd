@echo off
rem Opens Pitwall on the page Live, for race day or to practise with a recorded race.
call "%~dp0scripts\pitwall.cmd" raceday %*
exit /b %errorlevel%
