@echo off
setlocal
if not exist "%~dp0resources\backend\OpenFlightFaceImpactBackend.exe" (
  echo Python backend missing. Extract the complete Windows bundle before starting.
  pause
  exit /b 1
)
start "" /d "%~dp0." /wait "%~dp0OpenFlight Face Impact.exe"
exit /b %errorlevel%
