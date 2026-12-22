@echo off
rem Opens Triple's settings window (memory, schedules, learned tasks and history too).
start "" "%~dp0python\pythonw.exe" -I -m triple config
