@echo off
setlocal
cd /d "%~dp0"

where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo FFmpeg was not found on PATH. Install FFmpeg and try again.
    pause
    exit /b 1
)

call "%~dp0setup-galemu.bat"
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)

set "ROM_PATH=%~dp0rom\galaxian.zip"
if not exist "%ROM_PATH%" set "ROM_PATH=%~dp0rom\galaxian"

"%PYTHON_EXE%" -m galemu --rom-path "%ROM_PATH%" --display --scale 3 --record "%~dp0demo.mp4"
if errorlevel 1 (
    echo.
    echo The recording did not complete. Put galaxian.zip in the rom folder and check the message above.
    pause
) else (
    echo.
    echo Recording saved to "%~dp0demo.mp4"
)
endlocal
