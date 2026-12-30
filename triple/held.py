"""What Triple holds down (ctrl for a shortcut, the button for a drag), so that nothing stays down.

Windows does not let go of a key when the program that pressed it is ended by force, and drops what that program was
still sending, also the second half of one SendInput: 6 of 150 such endings left ctrl down with the whole shortcut in one
call, as many as with a call for each key. So what is held is written down for as long as it is, and somebody who is still
there lets go of it: a small process beside Triple that is there while it presses keys, else the window that ended the
tools, else the next Triple.

This file is also what that small process runs, by itself: nothing of Triple is imported at the top.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

BUTTONS = {"left": (1, 0x0004), "right": (2, 0x0010), "middle": (4, 0x0040)}  # its number, MOUSEEVENTF_..UP
REST_S = 60.0  # without a key for so long, the small process goes


def _folder() -> Path:
    from .logs import log_path

    return log_path().parent


@contextmanager
def held(keys: list, folder: Path | None = None):
    """While these are down: numbers of keys, or the name of a button."""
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
    if sys.platform == "win32" and folder is None:
        _watched()
    return note


_WATCHER: list = [None, threading.Lock()]


def _watched() -> None:
    """See that the small process is there. It is started beside the press, which does not wait for it."""
    if (_WATCHER[0] is None or _WATCHER[0].poll() is not None) and _WATCHER[1].acquire(blocking=False):
        threading.Thread(target=_start, name="triple-held", daemon=True).start()


def _start() -> None:
    nothing = subprocess.DEVNULL  # Triple's own stdin and stdout carry its messages
    try:
        _WATCHER[0] = subprocess.Popen([sys.executable, "-I", "-S", __file__, str(os.getpid()), str(_folder())],
                                       stdin=nothing, stdout=nothing, stderr=nothing, creationflags=0x08000000)
    except OSError:
        pass  # then the next Triple does it
    finally:
        _WATCHER[1].release()


def watch(pid: int, folder: Path, rest: float = REST_S) -> None:
    """Until Triple is no more, or has not pressed a key for a while."""
    def written() -> float:
        try:
            return folder.stat().st_mtime  # a note that comes or goes changes it
        except OSError:
            return 0.0

    seen, used = written(), time.monotonic()
    while _alive(pid, wait=5.0):
        now = written()
        if now != seen or (folder / f"held-{pid}.json").exists():
            seen, used = now, time.monotonic()
        elif time.monotonic() - used > rest:
            return
    let_go_for_the_dead(folder)


def forget(note: Path | None = None, folder: Path | None = None) -> None:
    try:
        (note or (folder or _folder()) / f"held-{os.getpid()}.json").unlink(missing_ok=True)
    except OSError:
        pass


def _alive(pid: int, wait: float = 0.0) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            pass
        time.sleep(wait)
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
        return kernel.WaitForSingleObject(handle, int(wait * 1000)) == 0x102  # WAIT_TIMEOUT: still running
    finally:
        kernel.CloseHandle(handle)


def _let_go(key) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    if key in BUTTONS:
        number, up = BUTTONS[key]
        if (user32.GetAsyncKeyState(number) | (user32.GetAsyncKeyState(3 - number) if number < 3 else 0)) & 0x8000:  # left and right may be swapped
            user32.mouse_event(up, 0, 0, 0, 0)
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


if __name__ == "__main__":
    watch(int(sys.argv[1]), Path(sys.argv[2]))
