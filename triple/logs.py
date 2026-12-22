"""Triple's log file: what it says on the console also goes to %LOCALAPPDATA%\\triple\\triple.log (or
~/.local/state/triple on other systems), with times. Needed when Triple runs with no console at all
(started with Windows, from the tray), and for `triple report`.

Only stderr is copied: stdout carries the MCP protocol and the pane's JSON lines and is never touched.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

_LOCK = threading.Lock()


def log_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "triple" / "triple.log"
    return Path.home() / ".local" / "state" / "triple" / "triple.log"


class _Tee:
    """stderr that also writes each line to the log, with the time and the part of Triple it came from."""

    def __init__(self, console, path: Path, part: str, max_bytes: int) -> None:
        self._console, self._path, self._part, self._max = console, path, part, max_bytes
        self._pending = ""
        self.encoding = getattr(console, "encoding", None) or "utf-8"

    def write(self, text: str) -> int:
        if self._console is not None:
            try:
                self._console.write(text)
            except Exception:  # noqa: BLE001 - a console that went away must not stop the log
                pass
        self._pending += text
        while "\n" in self._pending:
            line, self._pending = self._pending.split("\n", 1)
            if line.strip():
                self._log(line)
        return len(text)

    def _log(self, line: str) -> None:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with _LOCK:
            try:
                if self._path.exists() and self._path.stat().st_size > self._max:
                    old = self._path.with_suffix(".log.1")
                    old.unlink(missing_ok=True)
                    self._path.rename(old)
                with self._path.open("a", encoding="utf-8") as f:
                    f.write(f"{stamp} {self._part}: {line}\n")
            except OSError:
                pass  # a full or locked disk: the console still has it

    def flush(self) -> None:
        if self._console is not None:
            try:
                self._console.flush()
            except Exception:  # noqa: BLE001
                pass

    def isatty(self) -> bool:
        return bool(self._console is not None and getattr(self._console, "isatty", lambda: False)())

    def fileno(self) -> int:
        if self._console is None:
            raise OSError("no console")
        return self._console.fileno()

    def reconfigure(self, **kw) -> None:
        if self._console is not None and hasattr(self._console, "reconfigure"):
            self._console.reconfigure(**kw)


def start_log(part: str, path: Path | None = None, max_bytes: int = 1_000_000) -> Path:
    """Copy stderr to the log from now on (with pythonw there is no stderr: the log alone gets it)."""
    path = Path(path) if path else log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return path
    console = sys.stderr
    if isinstance(console, _Tee):  # started twice: keep the first
        return path
    sys.stderr = _Tee(console, path, part, max_bytes)
    print(f"[triple] started ({part}), log: {path}", file=sys.stderr)
    return path


def tail(path: Path | None = None, lines: int = 200) -> str:
    path = Path(path) if path else log_path()
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return ""
