"""Where Triple is installed on this PC: %APPDATA%\\triple\\python.txt, one Python per line, last used first.

Triple writes its own Python there each time it starts (Setup-Venv.cmd starts it once too), so `/triple` in
the Claude app and the plugin's MCP launcher find a .venv in any folder without asking. Only Pythons that
have run Triple get in: a .venv that merely sits in an open folder does not. Plain UTF-8 lines, because the
Claude app pane reads the file with `type`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .config import default_config_path

KEEP = 5


def pythons_path() -> Path:
    return default_config_path().with_name("python.txt")


def known_pythons(path: Path | None = None) -> list[str]:
    try:
        lines = (path or pythons_path()).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [line.strip() for line in lines if line.strip()]


def python_here(python: str | None = None) -> str:
    """This Python as a program that can be listened to: python.exe where pythonw.exe (no console, no output) runs Triple."""
    exe = Path(python or sys.executable)
    plain = exe.with_name("python.exe")
    return str(plain if exe.name.lower() == "pythonw.exe" and plain.is_file() else exe)


def remember_python(python: str | None = None, path: Path | None = None) -> None:
    """Put this Python first. Never raises: not being able to write must not stop Triple."""
    try:
        path = path or pythons_path()
        exe = python_here(python)  # the pane needs its output
        old = known_pythons(path)
        new = [exe] + [p for p in old if p.lower() != exe.lower() and Path(p).is_file()]
        new = new[:KEEP]
        if new == old:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text("\n".join(new) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, ValueError):
        pass
