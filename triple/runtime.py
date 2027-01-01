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

import os
import time
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json

MODES = ("dry", "drive", "guide", "background")


def default_mode_path() -> Path:
    helper = os.environ.get("TRIPLE_HELPER")  # one of Triple's helpers has its own (triple.helpers)
    return default_config_path().parent / (f"helper-{helper}.json" if helper else "runtime.json")


_READ: dict[str, tuple] = {}  # path: (how the file was, what stood in it)


def _load(path: str | Path | None) -> dict:
    """Asked for ten times a second to see a stop: read again only when it was written since."""
    path = Path(path or default_mode_path())
    try:
        now = os.stat(path)
        how = (now.st_mtime_ns, now.st_size, now.st_ino)
    except FileNotFoundError:
        return {}
    except OSError:  # somebody has it for a moment
        return read_json(path, {})
    known = _READ.get(str(path))
    if known is None or known[0] != how or time.time_ns() - now.st_mtime_ns < 2_000_000_000:  # two writes may share a moment
        known = _READ[str(path)] = (how, read_json(path, {}))
    return dict(known[1])


def _change(path: str | Path | None, **values) -> None:
    """The pane, the voice bridge and the MCP server all write here: one change at a time, none lost."""
    path = Path(path or default_mode_path())
    with locked(path):
        write_json(path, {**read_json(path, {}), **values}, None)


def read_mode(path: str | Path | None = None) -> str | None:
    mode = _load(path).get("mode")
    return mode if mode in MODES else None


def write_mode(mode: str, path: str | Path | None = None) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    _change(path, mode=mode)


def read_pace(path: str | Path | None = None) -> tuple[str, str] | None:
    """(the speed of the mouse asked for in words, what the setting was then)."""
    pace = _load(path).get("pace")
    return (str(pace[0]), str(pace[1])) if isinstance(pace, list) and len(pace) == 2 else None


def write_pace(speed: str | None, was: str, path: str | Path | None = None) -> None:
    _change(path, pace=[speed, was] if speed else None)


def read_fast(path: str | Path | None = None) -> bool:
    """The ⚡ switch of the Triple pane: the fastest preset for the mouse and typing."""
    return _load(path).get("fast") is True


def write_fast(on: bool, path: str | Path | None = None) -> None:
    _change(path, fast=bool(on))


def reset_mode(live: bool, path: str | Path | None = None) -> None:
    """At server start: the server's own flag decides, not a file left from an earlier session."""
    _change(path, mode="drive" if live else "dry", monitor=None)


def write_busy(on: bool, path: str | Path | None = None) -> None:
    """Triple's own window: is it at work? Its bar on the screen is there only then."""
    _change(path, app_busy=bool(on))


def read_busy(path: str | Path | None = None) -> bool:
    return _load(path).get("app_busy") is True


def show_app(path: str | Path | None = None) -> None:
    """Triple was started again while it runs: the window that is there comes to the front."""
    _change(path, app_show=time.time())


def show_app_after(t: float, path: str | Path | None = None) -> bool:
    at = _load(path).get("app_show")
    return isinstance(at, (int, float)) and at > t


def request_stop(path: str | Path | None = None) -> None:
    _change(path, stop_at=time.time())


def note_request(path: str | Path | None = None, words: str | None = None) -> None:
    """The user asked for something new: a stop from before it is over, in every process. `words`: what they said; the last of it is kept to tell
    what they want themselves from what a page or a file says."""
    if words is not None:
        write_json(_said_path(path), {"said": (user_said(path) + "\n" + words)[-4000:]}, None)
    _change(path, asked_at=time.time())


def _said_path(path: str | Path | None) -> Path:
    path = Path(path or default_mode_path())
    return path.with_name(path.name + ".said")


def user_said(path: str | Path | None = None) -> str:
    """The user's own last words, "" when nobody noted them."""
    said = read_json(_said_path(path), {}).get("said")
    return said if isinstance(said, str) else ""


def last_asked(path: str | Path | None = None) -> str:
    """Names the user's request that is being worked on, "" when none was noted."""
    at = _load(path).get("asked_at")
    return str(at) if isinstance(at, (int, float)) else ""


def note_phone(phone: str, path: str | Path | None = None, left: bool = False) -> None:
    """The user asked for it on this phone ("": at the PC): they are asked there as well before something final. `left`: they said
    that they go away or want to hear of it later, so every question goes to their phone at once."""
    _change(path, phone=phone, left=left)


def has_left(path: str | Path | None = None) -> bool:
    return _load(path).get("left") is True


def asked_on(path: str | Path | None = None) -> str:
    return str(_load(path).get("phone") or "")


def note_work(work: str, path: str | Path | None = None) -> None:
    """Which request of the user is being worked on ("": none): files written for it are taken back together."""
    _change(path, work=work)


def work_now(path: str | Path | None = None) -> str:
    work = _load(path).get("work")
    return work if isinstance(work, str) else ""


def asked_after(t: float, path: str | Path | None = None) -> bool:
    at = _load(path).get("asked_at")
    return isinstance(at, (int, float)) and at > t


def write_monitor(number: int | None, path: str | Path | None = None) -> None:
    """The monitor the MCP server works on now, so `triple voice` sends the picture of the same one."""
    _change(path, monitor=number)


def read_monitor(path: str | Path | None = None) -> int | None:
    n = _load(path).get("monitor")
    return n if isinstance(n, int) and n > 0 else None


HOLD_S = 6.0  # a hold nobody ends is over by then


def hold_hands(on: bool, path: str | Path | None = None) -> None:
    """The user speaks while Claude acts: no next step begins until it is clear what they want."""
    _change(path, hold_until=time.time() + HOLD_S if on else 0)


PAUSE_S = 1800.0  # "잠깐": until the user says to go on, at most this long


def pause_hands(on: bool, path: str | Path | None = None) -> None:
    _change(path, pause_until=time.time() + PAUSE_S if on else 0)


def hands_paused(path: str | Path | None = None) -> bool:
    until = _load(path).get("pause_until")
    return isinstance(until, (int, float)) and 0 < until - time.time() <= PAUSE_S


def hands_held(path: str | Path | None = None) -> bool:
    if hands_paused(path):
        return True
    until = _load(path).get("hold_until")
    return isinstance(until, (int, float)) and 0 < until - time.time() <= HOLD_S


def cut_claude(path: str | Path | None = None) -> None:
    """Only the tools Claude is using now stop: its turn is over, the user's request may go on in other words."""
    _change(path, cut_at=time.time())


def last_stop(path: str | Path | None = None, cuts: bool = False) -> float:
    """When the last stop came; `cuts`: for Claude's own tools, which end with its turn as well."""
    data = _load(path)
    return max(at if isinstance(at, (int, float)) else 0.0 for at in (data.get("stop_at"), data.get("cut_at") if cuts else 0))


def stop_requested_after(t: float, path: str | Path | None = None) -> bool:
    return last_stop(path) > t
