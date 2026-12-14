@echo off
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-dev.ps1"
if errorlevel 1 (
    echo.
    echo Development setup failed.
    pause
    exit /b 1
)

echo.
echo Installing frontend dependencies with npm ci...
call npm ci --prefix frontend
if errorlevel 1 (
    echo.
    echo npm ci failed. Install Node.js and make sure npm is on PATH.
    pause
    exit /b 1
)

echo.
echo Frontend dependencies installed.
pause
