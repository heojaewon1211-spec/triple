@echo off
rem Double-click once: makes .venv with Python 3.11 and installs Triple into it.
rem If Python 3.11 is missing, it installs it with winget (for this user only).
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY311=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"

call :find311
if not defined PY (
  where winget >nul 2>&1
  if errorlevel 1 (
    echo Python 3.11 was not found, and winget is not available to install it.
    echo Install Python 3.11 from https://www.python.org/downloads/ and run this again.
    goto :fail
  )
  echo Python 3.11 was not found. Installing it with winget...
  winget install --id Python.Python.3.11 -e --scope user --accept-package-agreements --accept-source-agreements
  call :find311
  if not defined PY (
    echo Python 3.11 is still not found. Open a new window and run this again.
    goto :fail
  )
)
echo Using Python 3.11: %PY%

if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :fail
".venv\Scripts\python.exe" -m pip install -e ".[mcp,voice,windows]" || goto :fail
".venv\Scripts\triple.exe" doctor
pause
exit /b 0

:find311
set "PY="
py -3.11 --version >nul 2>&1 && set "PY=py -3.11" && exit /b 0
if exist "%PY311%" set "PY="%PY311%""
exit /b 0

:fail
echo Setup failed. See the messages above.
pause
exit /b 1
