@echo off
rem Gathers what is publicly known about the next race: times, drivers, results, grid, weather and news. Then it stores the forecast.
call "%~dp0scripts\pitwall.cmd" next %*
exit /b %errorlevel%
