@echo off
rem Double-click: Triple listens (call it by name), shows what it would do, clicks nothing.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\triple.exe" (
  echo Triple is not installed yet. Double-click Setup-Venv.cmd in this folder ^(it uses Python 3.10 or newer^),
  echo or run:  py -3 -m venv .venv  and  .venv\Scripts\pip install -e ".[mcp,voice,windows]"
  echo The easiest way is the Triple MSI from the latest release.
  echo   claude   - sign in once with your Claude plan
  pause
  exit /b 1
)
".venv\Scripts\triple.exe" voice --always %*
pause
