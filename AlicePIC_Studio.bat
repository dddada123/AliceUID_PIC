@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AliceUID_PIC Studio

set "PYEXE="

if exist "%~dp0studio\data\python_path.txt" (
    set /p CAND=<"%~dp0studio\data\python_path.txt"
    call :probe "%CAND%"
)

for /d %%d in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do (
    if not defined PYEXE call :probe "%%d\python.exe"
)

if not defined PYEXE (
    for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do call :probe "%%i"
)

if not defined PYEXE (
    for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)" 2^>nul') do call :probe "%%i"
)

if not defined PYEXE (
    echo.
    echo   [AlicePIC Studio] PySide6 / Pillow not found, installing dependencies...
    echo.
    if exist "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe" (
        "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe" -m pip install -r "%~dp0requirements-studio.txt"
        call :probe "%USERPROFILE%\.workbuddy\binaries\python\versions\3.13.12\python.exe"
    ) else (
        py -3 -m pip install -r "%~dp0requirements-studio.txt" 2>nul || python -m pip install -r "%~dp0requirements-studio.txt"
        for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do call :probe "%%i"
        if not defined PYEXE for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)" 2^>nul') do call :probe "%%i"
    )
)

if not defined PYEXE (
    echo.
    echo   Failed to locate Python with PySide6 and Pillow.
    echo   Please run: pip install -r requirements-studio.txt
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0studio\data" mkdir "%~dp0studio\data"
> "%~dp0studio\data\python_path.txt" echo %PYEXE%

set "PYW=%PYEXE:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PYEXE%"

start "" "%PYW%" "%~dp0studio\main.py"
exit /b 0

:probe
if defined PYEXE exit /b
if not exist "%~1" exit /b
"%~1" -c "import PySide6, PIL" >nul 2>nul
if errorlevel 1 exit /b
set "PYEXE=%~1"
exit /b
