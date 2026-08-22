@echo off
setlocal
cd /d "%~dp0"

call "%~dp0setup-galemu.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)

"%PYTHON_EXE%" -m galemu --rom-directory "%~dp0rom\galaxian" --display --scale 3
if errorlevel 1 (
    echo.
    echo Galemu could not start. Check that Python, pygame-ce, and the ROM files are installed.
    pause
)
endlocal
