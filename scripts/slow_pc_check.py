"""Triple on a slow PC: everything here runs on one processor of this one. Does it all come up, and what does it cost
while nothing is going on?

    python scripts/slow_pc_check.py [--code DIR]      DIR: another Triple to measure the same way, without limits
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_TOOLS = """import sys
from pathlib import Path
from triple.app import console_python
from triple.claude_session import write_mcp_config
write_mcp_config(Path(sys.argv[1]), live=True, speak=False, python=console_python(), extra_args=["--app", "--monitor", "1"])
"""


def main() -> int:
    import psutil

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--code", default=str(ROOT))
    code = Path(ap.parse_args().code).resolve()
    ours, failed = code == ROOT, []
    sys.stdout.reconfigure(encoding="utf-8")
    psutil.Process().cpu_affinity([0])  # and with it all that is started from here
    home = Path(tempfile.mkdtemp())
    env = {**os.environ, "PYTHONPATH": str(code), "PYTHONIOENCODING": "utf-8", "TRIPLE_SLOW_PC": "yes", "APPDATA": str(home)}

    def report(name: str, value: float, unit: str, most: float) -> None:
        ok = value <= most or not ours
        failed.extend([] if ok else [name])
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {value:.1f} {unit}" + (f" (at most {most:g})" if ours else ""), flush=True)

    def family(p: psutil.Process) -> list[psutil.Process]:
        return [p, *p.children(recursive=True)]

    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, [ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
    k.QueryProcessCycleTime.argtypes, k.CloseHandle.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)], [ctypes.c_void_p]

    def cycles(pid: int) -> int:
        """The processor times Windows gives are counted in ticks: what works for 5 ms and rests is hardly in them."""
        h, n = k.OpenProcess(0x1000, 0, pid), ctypes.c_uint64()
        if h:
            k.QueryProcessCycleTime(h, ctypes.byref(n))
            k.CloseHandle(h)
        return n.value

    first, until = cycles(os.getpid()), time.perf_counter() + 1.0
    while time.perf_counter() < until:
        pass
    a_second = cycles(os.getpid()) - first

    def busy(p: psutil.Process, seconds: float) -> float:
        """Percent of the one processor."""
        before = {q.pid: cycles(q.pid) for q in family(p)}
        time.sleep(seconds)
        return 100 * sum(max(0, cycles(pid) - n) for pid, n in before.items()) / a_second / seconds

    def holds(p: psutil.Process) -> float:
        total = 0
        for q in family(p):
            try:
                total += q.memory_full_info().uss
            except psutil.Error:
                pass
        return total / 2**20

    u = ctypes.windll.user32
    u.FindWindowW.argtypes, u.FindWindowW.restype = [ctypes.c_wchar_p, ctypes.c_wchar_p], ctypes.c_void_p
    for f in (u.IsWindowVisible, u.PostMessageW):
        f.argtypes = [ctypes.c_void_p] + ([ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p] if f is u.PostMessageW else [])

    print(f"Triple in {code}, on one processor; the screen is {u.GetSystemMetrics(0)} x {u.GetSystemMetrics(1)}", flush=True)
    began = time.monotonic()
    app = psutil.Process(subprocess.Popen([sys.executable, "-m", "triple", "app"], env=env, cwd=home).pid)
    try:
        hwnd = None
        while time.monotonic() - began < 90 and not (hwnd and u.IsWindowVisible(hwnd)):
            time.sleep(0.1)
            hwnd = u.FindWindowW(None, "Triple")
        report("the window is there after", time.monotonic() - began, "s", 45)
        time.sleep(15)
        report("the window, nothing going on", busy(app, 10), "% of the processor", 8)
        report("the window holds", holds(app), "MB", 600)
        u.PostMessageW(hwnd, 0x10, None, None)  # its ×: it stays beside the clock
        time.sleep(8)
        report("beside the clock", busy(app, 8), "% of the processor", 6)
        report("beside the clock it holds", holds(app), "MB", 500)
    finally:
        for q in reversed(family(app)):
            try:
                q.kill()
            except psutil.Error:
                pass

    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    config = home / "mcp.json"
    subprocess.run([sys.executable, "-c", _TOOLS, str(config)], env=env, cwd=home, check=True)
    server = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["triple"]

    async def tools() -> None:
        began = time.monotonic()
        params = StdioServerParameters(command=server["command"], args=server["args"], env=env)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            await session.list_tools()
            report("Claude's tools are there after", time.monotonic() - began, "s", 60)
            began = time.monotonic()
            said = await asyncio.wait_for(session.call_tool("open_app", {"name": "notepad"}), 120)
            text = " ".join(getattr(c, "text", "") for c in said.content)
            report(f"a program is open and in front ({text[:70]!r}) after", time.monotonic() - began if "opened" in text else 999, "s", 25)
            began = time.monotonic()
            await asyncio.wait_for(session.call_tool("screenshot", {}), 60)
            report("a picture of the screen after", time.monotonic() - began, "s", 6)
            me = psutil.Process()
            helper = next(p for p in me.children() if "mcp" in " ".join(p.cmdline()))
            await asyncio.sleep(3)
            report("just after a task", await asyncio.to_thread(busy, helper, 10), "% of the processor", 16)
            await asyncio.sleep(42)
            report("a minute after a task", await asyncio.to_thread(busy, helper, 10), "% of the processor", 3)
            report("the tools hold", holds(helper), "MB", 250)

    asyncio.run(tools())
    subprocess.run(["taskkill", "/f", "/im", "notepad.exe"], capture_output=True)
    print("failed: " + ", ".join(failed) if failed else "all well", flush=True)
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
