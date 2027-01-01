"""Does the installed Triple 2.10.0 get slower with many open windows?   python eval_windows.py calc|notepad|minimized"""
import asyncio, os, statistics, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
from eval_common import *
import psutil
KIND = sys.argv[1]; EXE = {"calc": "calc.exe", "notepad": "notepad.exe", "minimized": "calc.exe"}[KIND]; mine = []
def more(n):
    si = subprocess.STARTUPINFO(); si.dwFlags = 1; si.wShowWindow = 7 if KIND == "minimized" else 4
    for _ in range(n): mine.append(subprocess.Popen([EXE], startupinfo=si)); time.sleep(.5)
    time.sleep(3)
def windows(): return len(titles())
async def main():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    url = serve(); chrome(url + "/"); await asyncio.sleep(8)
    async with stdio_client(StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--live"], env=dict(os.environ))) as (r, w), ClientSession(r, w) as s:
        await s.initialize(); server = next(p for p in psutil.Process().children(recursive=True) if "triple" in " ".join(p.cmdline()))
        async def round_(name):
            await s.call_tool("use_window", {"title": "신청서"}); out = {}
            for i in range(12):
                for tool, given in (("screenshot", {}), ("press_key", {"keys": "Home"}), ("scroll", {"x": 500, "y": 500, "direction": "down" if i % 2 else "up", "amount": 3}), ("use_window", {"title": "신청서"}), ("list_elements", {}), ("press_element", {"text": "저장"})):
                    t = time.perf_counter(); await s.call_tool(tool, given); out.setdefault(tool, []).append(1000 * (time.perf_counter() - t))
            print(f"WIN|{KIND}|{name}|windows {windows()}|" + " ".join(f"{k} {statistics.median(v):.0f}" for k, v in out.items()) + f"|server alone rss {server.memory_info().rss / 2**20:.0f} handles {server.num_handles()} threads {server.num_threads()}", flush=True)
        await round_("0")
        for n in (5, 5, 10, 13): more(n); await round_(f"+{len(mine)}")
        for x in ("calc.exe", "win32calc.exe", "CalculatorApp.exe", "notepad.exe"): subprocess.run(["taskkill", "/f", "/im", x], capture_output=True)
        await asyncio.sleep(3); await round_("all closed")
asyncio.run(main()); os._exit(0)
