@echo off
rem Starts FretLab:  commands\run.cmd  (Command Prompt; works from anywhere)
rem Runs the app with the project's virtual environment, from src\ (as `python -m gui.main` there).
setlocal
set "ROOT=%~dp0.."
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo No virtual environment at .venv ^(expected %PYTHON%^). 1>&2
    exit /b 1
)
pushd "%ROOT%\src"
"%PYTHON%" -m gui.main %*
set "CODE=%ERRORLEVEL%"
popd
exit /b %CODE%
