@echo off
setlocal
cd /d "%~dp0"
title Sadhana Honey
echo ============================================================
echo    Sadhana Honey - setup and start
echo ============================================================

rem ---- find Python 3
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
    echo Python is not installed.
    echo Install Python 3.11+ from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" in the installer, then run this file again.
    pause
    exit /b 1
)

rem ---- private Python environment for this project
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python environment .venv ...
    %PY% -m venv .venv || goto :fail
)

rem ---- install packages (only when requirements.txt changed)
fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if errorlevel 1 (
    echo [2/3] Installing packages, this takes a minute the first time ...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
    copy /y requirements.txt ".venv\requirements.installed" >nul
) else (
    echo [2/3] Packages already installed.
)

rem ---- .env, database, tables, sample products, tests (first time) and start
echo [3/3] Database setup and start ...
".venv\Scripts\python.exe" setup_sadhana.py %*
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo Something went wrong - read the message above.
pause
exit /b 1
