@echo off
rem Starts FretLab: double-click (or run from a terminal). Keep this window open while the app runs.
setlocal
cd /d "%~dp0..\..\src"
if not exist "..\.venv\Scripts\python.exe" (
    echo FretLab isn't set up yet: run setup.bat first.
    pause
    exit /b 1
)
echo Starting FretLab ^(this window closes with the app^)...
"..\.venv\Scripts\python.exe" -m gui.main %*
if errorlevel 1 pause
