@echo off
rem Double-click once: makes .venv with Python 3.11 and installs Triple into it.
chcp 65001 >nul
cd /d "%~dp0"
py -3.11 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 was not found. Install it from python.org, or run:
  echo   winget install Python.Python.3.11
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :fail
".venv\Scripts\python.exe" -m pip install -e ".[mcp,voice,windows]" || goto :fail
".venv\Scripts\triple.exe" doctor
pause
exit /b 0
:fail
echo Setup failed. See the messages above.
pause
exit /b 1
