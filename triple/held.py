"""What Triple holds down longer than a moment (ctrl for a click, the button for a drag), so that nothing stays down.

Windows does not let go of a key when the program that pressed it is ended by force. So what is held is written down
for as long as it is held, and the next Triple, or the window that ended the tools, lets go of what a dead one left.
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

BUTTON = "mouse"


def _folder() -> Path:
    from .logs import log_path

    return log_path().parent


@contextmanager
def held(keys: list, folder: Path | None = None):
    """While these are down: numbers of keys, or BUTTON."""
    if not keys:
        yield
        return
    note = write(keys, folder)
    try:
        yield
    finally:
        forget(note)


def write(keys: list, folder: Path | None = None) -> Path | None:
    note = (folder or _folder()) / f"held-{os.getpid()}.json"
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps(keys), encoding="utf-8")
    except OSError:
        return None  # it is pressed all the same: only a kill in this moment would leave it down
    return note


def forget(note: Path | None = None, folder: Path | None = None) -> None:
    try:
        (note or (folder or _folder()) / f"held-{os.getpid()}.json").unlink(missing_ok=True)
    except OSError:
        pass


def _alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            pass
        return True
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x00100000, 0, pid)  # SYNCHRONIZE
    if not handle:
        return ctypes.get_last_error() == 5  # there, but another's
    try:
        return kernel.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
    finally:
        kernel.CloseHandle(handle)


def _let_go(key) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    if key == BUTTON:
        if (user32.GetAsyncKeyState(1) | user32.GetAsyncKeyState(2)) & 0x8000:
            user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
    elif isinstance(key, int) and 0 < key < 256 and user32.GetAsyncKeyState(key) & 0x8000:
        user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), 0x0002 | (0x0001 if key in (0x5B, 0x5C, 0xA3, 0xA5) else 0), 0)


def let_go_after_a_kill(seconds: float = 0.5) -> None:
    """The same for a Triple that is being ended this moment: it takes Windows a little to be done with it."""
    end = time.monotonic() + seconds
    while next(_folder().glob("held-*.json"), None) and not let_go_for_the_dead() and time.monotonic() < end:
        time.sleep(0.05)


def let_go_for_the_dead(folder: Path | None = None, alive=_alive, let_go=None) -> list:
    """Let go of what a Triple that is no more was holding. Returns what that was."""
    if let_go is None:
        if sys.platform != "win32":
            return []
        let_go = _let_go
    gone = []
    for note in (folder or _folder()).glob("held-*.json"):
        pid = note.stem.partition("-")[2]
        try:
            if not pid.isdigit() or int(pid) != os.getpid() and alive(int(pid)):
                continue
            keys = json.loads(note.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            keys = []
        for key in reversed(keys if isinstance(keys, list) else []):
            let_go(key)
            gone.append(key)
        forget(note)
    return gone
