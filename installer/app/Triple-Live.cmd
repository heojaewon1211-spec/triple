@echo off
rem Triple, acting: listens (call it by name) and really clicks and types.
chcp 65001 >nul
cd /d "%USERPROFILE%"
"%~dp0python\python.exe" -I -m triple voice --always --live %*
pause
