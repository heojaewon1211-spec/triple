@echo off
rem Triple: listens (call it by name), shows what it would do, clicks nothing.
chcp 65001 >nul
cd /d "%USERPROFILE%"
"%~dp0python\python.exe" -I -m triple voice --always %*
pause
