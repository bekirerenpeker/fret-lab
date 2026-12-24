@echo off
rem FretLab setup: double-click (or run from a terminal). Makes the virtual environment (.venv) and installs
rem everything in requirements.txt. Run it again to repair or redo an install.
setlocal
cd /d "%~dp0..\.."
echo FretLab setup
echo.

rem ----- what the install needs -----
py -3.12 -c "import sys" >nul 2>&1
if errorlevel 1 goto no_python
where git >nul 2>&1
if errorlevel 1 goto no_git
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto no_build_tools
set "VCTOOLS="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VCTOOLS=%%i"
if not defined VCTOOLS goto no_build_tools
echo Found: Python 3.12, Git, Microsoft C++ Build Tools.

rem ----- the virtual environment -----
if exist ".venv\Scripts\python.exe" (
    echo Using the existing virtual environment ^(.venv^).
) else (
    echo Making the virtual environment ^(.venv^)...
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed

rem ----- the packages: PyTorch for NVIDIA GPUs (CUDA) if there is one, else for the CPU -----
set "REQUIREMENTS=requirements.txt"
where nvidia-smi >nul 2>&1
if errorlevel 1 (
    echo No NVIDIA GPU found: installing the CPU version of PyTorch ^(the models will be slow^).
    set "REQUIREMENTS=%TEMP%\fretlab-requirements-cpu.txt"
    ".venv\Scripts\python.exe" -c "import sys; lines = open('requirements.txt', encoding='utf-8').read().splitlines(); open(sys.argv[1], 'w', encoding='utf-8').write('\n'.join(l.replace('+cu128', '') for l in lines if not l.startswith('--extra-index-url')))" "%TEMP%\fretlab-requirements-cpu.txt"
    if errorlevel 1 goto failed
) else (
    echo NVIDIA GPU found: installing PyTorch with CUDA.
)
echo Installing the packages: this downloads a few GB and can take a while...
".venv\Scripts\python.exe" -m pip install -r "%REQUIREMENTS%"
if errorlevel 1 goto failed

echo.
echo Setup finished. Start FretLab with run.bat.
pause
exit /b 0

:no_python
echo Python 3.12 is not installed ^(or not found by the "py" launcher^).
echo Install it from https://www.python.org/downloads/ ^(Windows installer, 64-bit^), then run setup again.
goto stop
:no_git
echo Git is not installed. It's needed to download one of the packages ^(madmom^).
echo Install it from https://git-scm.com/download/win, then run setup again.
goto stop
:no_build_tools
echo The Microsoft C++ Build Tools are not installed. They're needed to build one of the packages ^(madmom^).
echo Install them from https://visualstudio.microsoft.com/visual-cpp-build-tools/
echo ^(in the installer, tick "Desktop development with C++"^), then run setup again.
goto stop
:failed
echo.
echo Setup failed: see the messages above.
:stop
echo.
pause
exit /b 1
