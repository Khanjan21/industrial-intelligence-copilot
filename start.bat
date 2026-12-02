@echo off
REM Industrial Intelligence Copilot - one-click start (Windows).
REM First run: creates the Python environment, installs packages, downloads models. Later runs start in seconds.
cd /d "%~dp0"
title Industrial Intelligence Copilot

where python >nul 2>nul
if errorlevel 1 (
    echo [copilot] Python 3.12 was not found. Install it from https://www.python.org/downloads/ and tick "Add to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [copilot] Creating the Python environment ^(first run only^)...
    python -m venv .venv
    if errorlevel 1 goto :failed
)

echo [copilot] Checking Python packages...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :failed

".venv\Scripts\python.exe" -m scripts.launch %*
goto :eof

:failed
echo [copilot] Setup failed - see the message above.
pause
exit /b 1
