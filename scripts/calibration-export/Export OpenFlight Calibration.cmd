@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Export-OpenFlight-Calibration.ps1"
set "result=%ERRORLEVEL%"
echo.
pause
exit /b %result%
