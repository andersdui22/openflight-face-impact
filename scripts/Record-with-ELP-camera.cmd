@echo off
rem Portable launcher. Sets the camera opt-in and starts the bundled app.
set OPENFLIGHT_FACE_IMPACT_CAMERA=1
start "" "%~dp0OpenFlight Face Impact.exe"
