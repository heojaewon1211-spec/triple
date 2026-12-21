@echo off
rem Is this PC ready for Triple? Says what is missing and how to fix it.
chcp 65001 >nul
cd /d "%USERPROFILE%"
"%~dp0python\python.exe" -I -m triple doctor
echo.
echo Claude credentials: not needed for voice; sign in once by running  claude  in a terminal.
pause
