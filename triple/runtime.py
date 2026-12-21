"""The acting mode and the stop signal, shared by the Triple pane, the voice bridge and the MCP server.

A small JSON file next to the config: {"mode": "dry" | "drive" | "guide" | "background", "stop_at": time}.
The server writes its own mode (from --live) when it starts, so yesterday's choice never carries over.
dry: actions are only drawn. drive: actions really run. guide: Triple never acts, it points (highlight,
arrow, annotate) and explains. background: clicks and typing go through Windows UI Automation, so the
user's own pointer and keyboard focus stay where they are. Raising the mode to drive or background is
confirmed on screen by the MCP server before the first action. "stop_at" is set when the user says 멈춰:
the server's actions stop as they do on Esc Esc.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .config import default_config_path

MODES = ("dry", "drive", "guide", "background")


def default_mode_path() -> Path:
    return default_config_path().parent / "runtime.json"


def _load(path: str | Path | None) -> dict:
    try:
        data = json.loads(Path(path or default_mode_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict, path: str | Path | None) -> None:
    path = Path(path or default_mode_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    for _ in range(20):  # Windows refuses a replace while another process reads the file: retry briefly
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    os.replace(tmp, path)


def read_mode(path: str | Path | None = None) -> str | None:
    mode = _load(path).get("mode")
    return mode if mode in MODES else None


def write_mode(mode: str, path: str | Path | None = None) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    data = _load(path)
    data["mode"] = mode
    _save(data, path)


def read_fast(path: str | Path | None = None) -> bool:
    """The ⚡ switch of the Triple pane: the fastest preset for the mouse and typing."""
    return _load(path).get("fast") is True


def write_fast(on: bool, path: str | Path | None = None) -> None:
    data = _load(path)
    data["fast"] = bool(on)
    _save(data, path)


def reset_mode(live: bool, path: str | Path | None = None) -> None:
    """At server start: the server's own flag decides, not a file left from an earlier session."""
    write_mode("drive" if live else "dry", path)


def request_stop(path: str | Path | None = None) -> None:
    data = _load(path)
    data["stop_at"] = time.time()
    _save(data, path)


def stop_requested_after(t: float, path: str | Path | None = None) -> bool:
    at = _load(path).get("stop_at")
    return isinstance(at, (int, float)) and at > t
