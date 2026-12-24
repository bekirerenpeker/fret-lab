@echo off
rem Updates yt-dlp (YouTube downloads): run it when downloading from YouTube stops working.
setlocal
cd /d "%~dp0..\.."
if not exist ".venv\Scripts\python.exe" (
    echo FretLab isn't set up yet: run setup.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade yt-dlp
if errorlevel 1 (
    echo Update failed: see the messages above.
) else (
    echo.
    echo Updated.
)
pause
