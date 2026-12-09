@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/windows/ and enable Add Python to PATH.
  pause
  exit /b 1
)
python server.py
if errorlevel 1 pause
