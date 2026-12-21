@echo off
rem Double-click once: makes .venv with Python 3.10 or newer and installs Triple into it.
rem Any installed Python from 3.10 up is used (3.11 first: the most tested). With none, Python 3.11 is
rem installed with winget (for this user only).
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY311=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
set "NEW_ENOUGH=import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"

call :findpy
if not defined PY (
  where winget >nul 2>&1
  if errorlevel 1 (
    echo Python 3.10 or newer was not found, and winget is not available to install it.
    echo Install Python 3.10 or newer from https://www.python.org/downloads/ and run this again.
    goto :fail
  )
  echo Python 3.10 or newer was not found. Installing Python 3.11 with winget...
  winget install --id Python.Python.3.11 -e --scope user --accept-package-agreements --accept-source-agreements
  call :findpy
  if not defined PY (
    echo Python is still not found. Open a new window and run this again.
    goto :fail
  )
)
echo Using: %PY%
%PY% -c "import sys; print('Python', sys.version.split()[0])"

rem A .venv made earlier with a Python older than 3.10 cannot run Triple: make it again.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "%NEW_ENOUGH%" >nul 2>&1
  if errorlevel 1 (
    echo The existing .venv uses a Python older than 3.10. Making it again...
    rmdir /s /q .venv
  )
)
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :fail
".venv\Scripts\python.exe" -m pip install -e ".[mcp,voice,windows]" || goto :fail
".venv\Scripts\triple.exe" doctor
pause
exit /b 0

:findpy
rem The Windows Python launcher first: 3.11, then newer, then 3.10, then whatever py -3 is if new enough.
set "PY="
for %%v in (3.11 3.12 3.13 3.14 3.10) do (
  if not defined PY py -%%v -c "%NEW_ENOUGH%" >nul 2>&1 && set "PY=py -%%v"
)
if defined PY exit /b 0
py -3 -c "%NEW_ENOUGH%" >nul 2>&1 && set "PY=py -3" && exit /b 0
rem No launcher: python on PATH (not the Microsoft Store stub, which fails this check), or a fresh winget 3.11.
python -c "%NEW_ENOUGH%" >nul 2>&1 && set "PY=python" && exit /b 0
if exist "%PY311%" set "PY="%PY311%""
exit /b 0

:fail
echo Setup failed. See the messages above.
pause
exit /b 1
