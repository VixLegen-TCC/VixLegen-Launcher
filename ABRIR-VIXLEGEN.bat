@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0launcher.py"
    if errorlevel 1 pause
    exit /b
)
where python.exe >nul 2>&1
if not errorlevel 1 (
    python "%~dp0launcher.py"
    if errorlevel 1 pause
    exit /b
)
echo Instale Python 3.11 ou superior com Tcl/Tk e adicione ao PATH.
start "" "https://www.python.org/downloads/windows/"
pause
