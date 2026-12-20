"""The acting mode, switchable while Triple runs (from the Triple pane in the Claude app).

A small JSON file next to the config: {"mode": "dry" | "drive" | "guide"}. Without it, the server's own
--live flag decides. dry: actions are only drawn. drive: actions really run. guide: Triple never acts, it
points (highlight, arrow, annotate) and explains, like a teacher at your shoulder.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .config import default_config_path

MODES = ("dry", "drive", "guide")


def default_mode_path() -> Path:
    return default_config_path().parent / "runtime.json"


def read_mode(path: str | Path | None = None) -> str | None:
    try:
        data = json.loads(Path(path or default_mode_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    mode = data.get("mode") if isinstance(data, dict) else None
    return mode if mode in MODES else None


def write_mode(mode: str, path: str | Path | None = None) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    path = Path(path or default_mode_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"mode": mode}), encoding="utf-8")
    os.replace(tmp, path)
