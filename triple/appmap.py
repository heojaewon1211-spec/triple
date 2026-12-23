"""The app map: which button led to which in each program, learned from what Triple did there.

"notepad.exe: File > Save As" lets Claude send the whole way in one do_steps instead of looking after each
press. Kept on this PC (%APPDATA%\\triple\\app-map.json); names of buttons only, never what was typed.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .config import default_config_path
from .filelock import locked
from .memory import looks_secret

MAX_APPS, MAX_WAYS = 60, 40


def map_path() -> Path:
    return default_config_path().with_name("app-map.json")


def exe_name(path: str) -> str:
    return re.split(r"[\\/]", path)[-1].casefold()


class AppMap:
    def __init__(self, path: Path | None = None, clock=time.monotonic) -> None:
        self.path = Path(path) if path else map_path()
        self._clock = clock
        self._last: tuple[str, str, float] | None = None

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def pressed(self, app: str, name: str) -> None:
        """A named button of `app` was pressed. Two presses in a row are one way through the app."""
        app, name, now = exe_name(app), " ".join(name.split())[:60], self._clock()
        last, self._last = self._last, (app, name, now) if app and name else None
        if not app or not name or looks_secret(name) or last is None or last[0] != app or last[1] == name \
                or now - last[2] > 30:
            return
        way = f"{last[1]} > {name}"
        try:
            with locked(self.path):
                data = self._load()
                ways = data.setdefault(app, {})
                ways[way] = ways.get(way, 0) + 1
                data[app] = dict(sorted(ways.items(), key=lambda kv: -kv[1])[:MAX_WAYS - 1])
                data[app][way] = ways[way]
                while len(data) > MAX_APPS:
                    data.pop(next(k for k in data if k != app))
                tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.path)
        except (OSError, RuntimeError):
            pass  # a convenience: the press itself went through

    def ways(self, app: str, limit: int = 12) -> list[str]:
        found = self._load().get(exe_name(app)) if app else None
        return [w for w, _ in sorted(found.items(), key=lambda kv: -kv[1])[:limit]] if found else []
