"""One change at a time to Triple's small JSON files, across threads and across processes.

The MCP server, `triple voice`, the settings window and a scheduled run may all change the same file: each
reads it, changes it and writes it back while holding `<file>.lock`, so none loses another's change.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import msvcrt
except ImportError:  # not Windows
    msvcrt = None
    import fcntl

_THREADS = threading.RLock()
_MINE = threading.local()  # .held: the files this thread is changing right now


def _try_lock(f) -> bool:
    try:
        if msvcrt is not None:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    if msvcrt is not None:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked(path: Path, timeout: float = 5.0):
    """Hold the lock of `path`. The system frees it when a process dies, so it is never left behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _THREADS, open(path.with_name(path.name + ".lock"), "a+b") as f:
        end = time.monotonic() + timeout
        while not _try_lock(f):
            if time.monotonic() > end:
                raise RuntimeError(f"{path.name}: 다른 Triple이 쓰는 중이에요. 잠시 뒤 다시 해 주세요.")
            time.sleep(0.02)
        _MINE.held = [*getattr(_MINE, "held", []), str(path)]
        try:
            yield
        finally:
            _MINE.held = _MINE.held[:-1]
            _unlock(f)


def read_json(path: Path, default, strict: bool = False):
    """What the file holds, or `default` when there is none. A read that fails for a moment (another program has the
    file) is tried again. While the file is being changed, a failure is never taken for an empty file: that would
    throw away everything in it. `strict`: it is an error for a reader, too."""
    path = Path(path)
    changing = strict or str(path) in getattr(_MINE, "held", [])
    for n in range(25):
        try:
            raw = path.read_bytes()
            break
        except FileNotFoundError:
            return default
        except OSError:
            if n == 24:
                if changing:
                    raise RuntimeError(f"{path.name}: 지금 읽을 수 없어서 바꾸지 않았어요. 잠시 뒤 다시 해 주세요.") from None
                return default
            time.sleep(0.02)
    try:
        data = json.loads(raw.decode("utf-8-sig"))  # Notepad may have put a mark in front
        if isinstance(data, type(default)):
            return data
    except ValueError:
        pass
    if changing and not strict and raw.strip():
        shutil.copy2(path, path.with_name(path.name + ".bad"))  # not readable: kept, not overwritten
    return default


def write_json(path: Path, data, indent: int | None = 1) -> None:
    """Whole or not at all."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
    except (OSError, ValueError):  # a full disk, or a name that is no text
        tmp.unlink(missing_ok=True)
        raise
    for n in range(25):  # Windows refuses while another process reads the file
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if n == 24:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.02)
