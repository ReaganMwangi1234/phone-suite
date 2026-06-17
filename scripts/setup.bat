@echo off
REM Double-click me to set up phone-suite.
echo Setting up phone-suite...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
echo.
pause
