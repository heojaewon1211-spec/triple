"""`triple report`: one text file with what it takes to fix a problem on this PC (version, Windows and
Python, the check, speeds, the settings file and the end of the log). Nothing is sent anywhere: the file
opens in Notepad, and the user decides whether to share it."""

from __future__ import annotations

import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from . import __version__
from .config import default_config_path
from .logs import log_path, tail


def _run_triple(args: list[str]) -> str:
    try:
        r = subprocess.run([sys.executable, *(["-I"] if sys.flags.isolated else []), "-m", "triple", *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600)
        return (r.stdout + r.stderr).strip()
    except Exception as exc:  # noqa: BLE001 - say what happened instead
        return f"(could not run: {exc})"


def build_report(run: Callable[[list[str]], str] = _run_triple, log: Path | None = None,
                 config: Path | None = None, bench: bool = True) -> str:
    log = Path(log) if log else log_path()
    config = Path(config) if config else default_config_path()
    try:
        settings = config.read_text(encoding="utf-8")
    except OSError:
        settings = "(no settings file: defaults)"
    parts = [
        f"Triple {__version__} report, {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"{platform.platform()}; Python {platform.python_version()} ({sys.executable})",
        "", "== triple doctor ==", run(["doctor"]),
        "", "== triple bench ==", run(["bench", "--repeat", "3"]) if bench else "(skipped)",
        "", f"== settings ({config}) ==", settings.strip(),
        "", f"== log, last lines ({log}) ==", tail(log, 300) or "(no log yet)",
    ]
    return "\n".join(parts) + "\n"


def write_report(folder: Path | None = None, bench: bool = True) -> Path:
    folder = Path(folder) if folder else log_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"triple-report-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    path.write_text(build_report(bench=bench), encoding="utf-8")
    return path
