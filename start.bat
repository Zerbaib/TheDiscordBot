@echo off
rem Start the bot on Windows:
rem   1. create / activate the virtual environment (.venv)
rem   2. install or update the requirements
rem   3. check the code with ruff and pyright (same checks as the editor)
rem   4. start MariaDB then the bot (db_server.py --bot)
rem Usage: start.bat [--no-check]   (--no-check skips step 3)
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating the virtual environment...
    py -3.13 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 goto :fail
)
echo [1/4] Activating the virtual environment
call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :fail

echo [2/4] Installing / updating the requirements
python -m pip install --quiet --upgrade pip
python -m pip install --quiet --upgrade -r requirements.txt -r requirements-dev.txt
if errorlevel 1 goto :fail

if /i "%~1"=="--no-check" (
    echo [3/4] Checks skipped
) else (
    echo [3/4] Checking the code: ruff
    ruff check . || goto :fail
    ruff format --check . || goto :fail
    echo [3/4] Checking the code: pyright strict
    pyright || goto :fail
)

echo [4/4] Starting the database and the bot (Ctrl+C to stop)
python db_server.py --bot
exit /b %errorlevel%

:fail
echo.
echo Start aborted: fix the error above (or use --no-check to skip the checks).
exit /b 1
