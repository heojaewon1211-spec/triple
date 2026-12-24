"""Start `triple voice` when the user signs in to Windows: one value under the user's own Run key (no admin),
run with pythonw so no console window opens; the tray icon is how it is stopped."""

from __future__ import annotations

import sys
from pathlib import PureWindowsPath

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Triple"


def _reg():
    import winreg

    return winreg


def command(python: str | None = None, live: bool = False, app: bool = False) -> str:
    exe = PureWindowsPath(python or sys.executable)  # Windows paths, also when tested elsewhere
    windowless = exe.with_name("pythonw.exe")
    if exe.name.lower() == "python.exe":
        exe = windowless  # beside python.exe in every Windows install, the MSI's included
    if app:  # Triple's own window, waiting in the notification area
        return f'"{exe}" -I -m triple app --hidden'
    return f'"{exe}" -I -m triple voice --always' + (" --live" if live else "")


def is_on(reg=None) -> bool:
    reg = reg or _reg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY, 0, reg.KEY_READ) as key:
            reg.QueryValueEx(key, NAME)
            return True
    except OSError:
        return False


def set_on(on: bool, reg=None, python: str | None = None, live: bool = False, app: bool = False) -> None:
    reg = reg or _reg()
    with reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            reg.SetValueEx(key, NAME, 0, reg.REG_SZ, command(python, live, app))
        else:
            try:
                reg.DeleteValue(key, NAME)
            except OSError:
                pass
