@echo off
rem One file with the check, speeds, settings and log, to share when asking for help. Opens in Notepad.
chcp 65001 >nul
"%~dp0python\python.exe" -I -m triple report
