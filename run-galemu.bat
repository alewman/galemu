@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE="
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "%TEMP%\galemu-rom-exclusion-validate\Scripts\python.exe" set "PYTHON_EXE=%TEMP%\galemu-rom-exclusion-validate\Scripts\python.exe"
if not defined PYTHON_EXE set "PYTHON_EXE=python"

set "PYTHONPATH=%~dp0src"
"%PYTHON_EXE%" -m galemu --rom-directory "%~dp0rom\galaxian" --display --scale 3
if errorlevel 1 (
    echo.
    echo Galemu could not start. Check that Python, pygame-ce, and the ROM files are installed.
    pause
)
endlocal
