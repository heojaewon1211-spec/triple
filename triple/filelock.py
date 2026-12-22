"""One change at a time to Triple's small JSON files, across threads and across processes.

The MCP server, `triple voice`, the settings window and a scheduled run may all change the same file: each
reads it, changes it and writes it back while holding `<file>.lock`, so none loses another's change.
"""

from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_THREADS = threading.RLock()


def _try_lock(f) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f) -> None:
    if sys.platform == "win32":
        import msvcrt

        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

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
        try:
            yield
        finally:
            _unlock(f)
