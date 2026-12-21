@echo off
rem Double-click: like Triple-Live, on the fastest settings (Haiku, low effort, instant mouse). Esc twice stops.
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\triple.exe" (
  echo Triple is not installed yet. In this folder run:
  echo   py -3.11 -m venv .venv
  echo   .venv\Scripts\pip install -e ".[mcp,voice]"
  echo   claude   - sign in once with your Claude plan
  pause
  exit /b 1
)
".venv\Scripts\triple.exe" voice --always --live --fastest %*
pause
