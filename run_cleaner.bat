@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "PY_EXE="
set "PY_ARGS="

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import telethon, fastapi, uvicorn" >nul 2>&1
    if not errorlevel 1 (
        set "PY_EXE=.venv\Scripts\python.exe"
        goto :run_app
    )
)

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PY_EXE=python"
    goto :check_deps
)

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PY_EXE=py"
    set "PY_ARGS=-3"
    goto :check_deps
)

echo.
echo [ERROR] Python 3.8 or newer was not found on this PC.
echo.
echo Please install Python:
echo   1. Download from https://www.python.org/downloads/
echo   2. Check the box "Add python.exe to PATH" during installation.
echo   3. Double-click run_cleaner.bat again.
echo.
pause
exit /b 1

:check_deps
"%PY_EXE%" %PY_ARGS% -c "import telethon, fastapi, uvicorn" >nul 2>&1
if not errorlevel 1 goto :run_app

echo.
echo [SETUP] First-time setup: installing dependencies...
if not exist ".venv\Scripts\python.exe" (
    "%PY_EXE%" %PY_ARGS% -m venv .venv >nul 2>&1
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if not errorlevel 1 (
        ".venv\Scripts\python.exe" -c "import telethon, fastapi, uvicorn" >nul 2>&1
        if not errorlevel 1 (
            set "PY_EXE=.venv\Scripts\python.exe"
            set "PY_ARGS="
            goto :run_app
        )
    )
)

"%PY_EXE%" %PY_ARGS% -m pip install --user --disable-pip-version-check -r requirements.txt >nul 2>&1
if errorlevel 1 (
    "%PY_EXE%" %PY_ARGS% -m pip install --disable-pip-version-check -r requirements.txt
)
if errorlevel 1 (
    echo.
    echo [ERROR] Could not install required packages.
    echo Check your internet connection and run run_cleaner.bat again.
    echo.
    pause
    exit /b 1
)

:run_app
echo.
"%PY_EXE%" %PY_ARGS% telegram_cleaner.py %*
echo.
pause
endlocal
