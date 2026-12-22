"""Opens the settings window on real Windows each way a person can, and says whether it shows and is in front.

    python -I scripts/settings_check.py [path to the python that has Triple] [Triple-Settings.cmd]
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import subprocess
import sys
import time
from pathlib import Path

user32 = ctypes.windll.user32


def windows() -> list[tuple[int, int]]:
    """(window, process) of every visible Triple settings window or message."""
    found: list[tuple[int, int]] = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(hwnd, _):
        title = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(hwnd, title, 200)
        if user32.IsWindowVisible(hwnd) and title.value == "Triple 설정":
            pid = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append((hwnd, pid.value))
        return True

    user32.EnumWindows(each, 0)
    return found


def look(label: str, open_it, wait: float = 15) -> bool:
    open_it()
    until = time.monotonic() + wait
    while time.monotonic() < until and not windows():
        time.sleep(0.25)
    time.sleep(1)
    shown = windows()
    front = bool(shown) and user32.GetForegroundWindow() == shown[0][0]
    print(f"  {'PASS' if shown and front else 'FAIL'}  {label}: {'shown' if shown else 'NOT shown'}, "
          f"{'in front' if front else 'not in front'}", flush=True)
    for _, pid in shown:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    time.sleep(0.5)
    return bool(shown and front)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    python = sys.argv[1] if len(sys.argv) > 1 else sys.executable
    config = Path(os.environ["APPDATA"]) / "triple" / "config.toml"
    kept = config.read_bytes() if config.exists() else None
    config.parent.mkdir(parents=True, exist_ok=True)
    detach = [python, "-I", "-m", "triple", "config", "--detach"]
    ok = []
    notepad = subprocess.Popen(["notepad.exe"])  # another window in front, as the Claude app is
    time.sleep(2)
    try:
        if len(sys.argv) > 2:
            ok.append(look("Start menu (Triple-Settings.cmd)", lambda: subprocess.run(["cmd", "/d", "/c", sys.argv[2]])))
        ok.append(look("triple config --detach", lambda: subprocess.run(detach)))
        ok.append(look("the Claude app pane (hidden, piped)", lambda: subprocess.run(
            detach, capture_output=True, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)))
        node = ("const r=require('child_process').spawnSync(process.argv[1],process.argv.slice(2),"
                "{windowsHide:true,timeout:20000});console.log('    node exit',r.status,String(r.stderr).slice(0,300))")
        ok.append(look("from Node, then it exits", lambda: subprocess.run(["node", "-e", node, *detach])))
        config.write_bytes(b"\xef\xbb\xbf" + 'live = false\nvoice_name = "가"\n'.encode())
        ok.append(look("config.toml saved with a BOM", lambda: subprocess.run(detach)))
        config.write_text("live = maybe\n", encoding="utf-8")
        ok.append(look("config.toml with a mistake", lambda: subprocess.run(detach)))
    finally:
        config.unlink(missing_ok=True)
        if kept is not None:
            config.write_bytes(kept)
        notepad.kill()
    print(f"settings window: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
