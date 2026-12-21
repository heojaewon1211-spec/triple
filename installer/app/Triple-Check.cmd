@echo off
rem Is this PC ready for Triple? Says what is missing and how to fix it.
chcp 65001 >nul
cd /d "%USERPROFILE%"
"%~dp0python\python.exe" -I -m triple doctor
pause
