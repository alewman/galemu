@echo off
setlocal
cd /d "%~dp0"

call "%~dp0setup-galemu.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)

set "ROM_PATH=%~dp0rom\galaxian.zip"
if not exist "%ROM_PATH%" set "ROM_PATH=%~dp0rom\galaxian"

"%PYTHON_EXE%" -m galemu --rom-path "%ROM_PATH%" --display --scale 3
if errorlevel 1 (
    echo.
    echo Galemu could not start. Put galaxian.zip in the rom folder and check the message above.
    pause
)
endlocal
