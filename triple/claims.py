"""Several Triples at once (1.7.0): one file is changed by one of them, and one question is asked at a time.

claims.json next to runtime.json: {path: who}. Each keeps what it has changed until its work is over, so nobody goes on
from a file that another one is still writing. Only for Triple's own window and its helpers (TRIPLE_APP).
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json

MAIN = "main"
_CARD = "card"


def claims_path() -> Path:
    return default_config_path().parent / "claims.json"


def me() -> str:
    slot = os.environ.get("TRIPLE_HELPER")
    return f"helper-{slot}" if slot else MAIN


def _on() -> bool:
    return os.environ.get("TRIPLE_APP") == "1"


def _key(path) -> str:
    return os.path.normcase(os.path.abspath(path))


def claim(files) -> str:
    """"" when all of `files` are ours now, else the name of the one that another Triple is working on."""
    keys = {_key(f): Path(f).name for f in files}
    if not _on() or not keys:
        return ""
    with locked(claims_path()):
        held = read_json(claims_path(), {})
        for key, name in keys.items():
            if held.get(key, me()) != me():
                return name
        write_json(claims_path(), {**held, **dict.fromkeys(keys, me())}, None)
    return ""


def free(who: str | None = None, path: Path | None = None) -> None:
    """The work of `who` is over (None: of everyone, when the window starts)."""
    path = path or claims_path()
    if not path.exists():
        return
    try:
        with locked(path):
            left = {} if who is None else {k: v for k, v in read_json(path, {}).items() if v != who and k != _CARD}
            write_json(path, left, None)
    except (OSError, RuntimeError):
        pass


@contextmanager
def one_card(seconds: float):
    """Two questions at once would lie on each other: the second one waits until the first is answered."""
    mine = f"{me()}:{os.getpid()}:{time.time()}"
    if not _on():
        yield
        return
    until = time.time() + 180
    while time.time() < until:
        try:
            with locked(claims_path()):
                held = read_json(claims_path(), {})
                card = held.get(_CARD)
                if not card or time.time() > card["until"]:
                    write_json(claims_path(), {**held, _CARD: {"who": mine, "until": time.time() + seconds + 3}}, None)
                    break
        except (OSError, RuntimeError):
            break
        time.sleep(0.1)
    try:
        yield
    finally:
        try:
            with locked(claims_path()):
                held = read_json(claims_path(), {})
                if (held.get(_CARD) or {}).get("who") == mine:
                    held.pop(_CARD)
                    write_json(claims_path(), held, None)
        except (OSError, RuntimeError):
            pass
