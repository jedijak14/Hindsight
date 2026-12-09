@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10+ is required to build Hindsight.exe.
  exit /b 1
)
python -m pip install --upgrade pyinstaller
if errorlevel 1 exit /b 1
python -m PyInstaller --clean --noconfirm Hindsight.spec
if errorlevel 1 exit /b 1
echo.
echo Build complete: %CD%\dist\Hindsight.exe
