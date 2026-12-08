@echo off
cd /d "%~dp0"
title Sadhana Honey - tests
if not exist ".venv\Scripts\python.exe" (
    echo Run START_SADHANA.bat once first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" setup_sadhana.py --test --no-run
pause
