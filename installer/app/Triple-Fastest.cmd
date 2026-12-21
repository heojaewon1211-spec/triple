@echo off
rem Triple, acting on the fastest settings (Haiku, quick ears, instant mouse).
chcp 65001 >nul
cd /d "%USERPROFILE%"
"%~dp0python\python.exe" -I -m triple voice --always --live --fastest %*
pause
