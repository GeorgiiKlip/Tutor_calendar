@echo off
cd /d "%~dp0"
"%LOCALAPPDATA%\Programs\Python\Python313\python.exe" -m tutor_calendar
if errorlevel 1 pause
