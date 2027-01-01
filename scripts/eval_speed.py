"""How fast the installed Triple 2.10.0 is and what it needs, on GitHub's Windows.   python eval_speed.py   (this Python has psutil and mcp)"""
import asyncio, json, os, platform, statistics, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
from eval_common import *
import psutil
def told(name, v, unit="ms", much=1000): v = sorted(v); print(f"SPEED|{name}|n {len(v)}|median {much * statistics.median(v):.0f}|p95 {much * v[int(.95 * (len(v) - 1))]:.0f}|most {much * v[-1]:.0f}|{unit}", flush=True)
print("MACHINE", platform.platform(), os.cpu_count(), "cores", round(psutil.virtual_memory().total / 2**30, 1), "GB", platform.processor())
size = sum(p.stat().st_size for p in Path(r"C:\Program Files\Triple").rglob("*") if p.is_file()); print(f"SPEED|installed size|{size / 2**20:.0f}|MB")
def app_start():
    t = time.perf_counter(); p = subprocess.Popen([PY, "-I", "-m", "triple", "app"], env={**os.environ, "APPDATA": home}); ok = until(lambda: title() == "Triple" or "Triple" in titles(), 60, .02); took = time.perf_counter() - t; return p, took if ok else 99
def end(p):
    for q in [*psutil.Process(p.pid).children(recursive=True), psutil.Process(p.pid)]:
        try: q.kill()
        except psutil.Error: pass
home = tempfile.mkdtemp(); cold = []
for i in range(6):
    p, took = app_start(); cold.append(took); time.sleep(8 if i < 5 else 45)
    if i == 5: print("MEMORY window, 45 s after the start", uses(p.pid)); a = uses(p.pid); time.sleep(60); b = uses(p.pid); print(f"SPEED|window at rest, processor|{100 * (b['cpu'] - a['cpu']) / 60:.2f}|% of one"); 
    end(p); time.sleep(1)
print(f"SPEED|window, the very first start|{1000 * cold[0]:.0f}|ms"); told("window, later starts", cold[1:])
async def tools():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    ready = []
    for i in range(5):
        t = time.perf_counter()
        async with stdio_client(StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--live"], env=dict(os.environ))) as (r, w), ClientSession(r, w) as s: await s.initialize(); n = len((await s.list_tools()).tools); ready.append(time.perf_counter() - t)
    told(f"tools ready ({n})", ready)
    url = serve(); chrome(url + "/"); await asyncio.sleep(8)
    async with stdio_client(StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--live"], env=dict(os.environ))) as (r, w), ClientSession(r, w) as s:
        await s.initialize(); me = next(p.pid for p in psutil.Process().children(recursive=True) if "triple" in " ".join(p.cmdline())); print("MEMORY tools, started", uses(me))
        async def many(name, tool, given, times=30, check=None):
            v, wrong = [], 0
            for i in range(times):
                CAME.clear(); g = given(i) if callable(given) else given; t = time.perf_counter(); got = await s.call_tool(tool, g); v.append(time.perf_counter() - t)
                if check and not until(lambda: check(i), 2): wrong += 1
            told(name, v); 
            if check: print(f"   wrong {wrong}/{times}")
        await many("picture of the screen", "screenshot", {}); await many("names on a page of 200 links", "list_elements", {}); await many("find a name", "find_element", {"text": "저장"})
        await many("press a button by name", "press_element", {"text": "저장"}, check=lambda i: any(k == "saved" for k, _ in CAME)); await many("press a link far down", "press_element", lambda i: {"text": f"소식 {i * 6 + 5}번"}, check=lambda i: ("item", str(i * 6 + 5)) in CAME)
        await many("write into a field", "type_into", lambda i: {"field": "이름", "text": f"김하늘 {i}"}, check=lambda i: ("name", f"김하늘 {i}") in CAME); await many("read the whole page", "read_page", {}); await many("scroll", "scroll", lambda i: {"x": 500, "y": 500, "direction": "down" if i % 2 else "up", "amount": 5})
        await many("three steps in one", "do_steps", lambda i: {"steps": [{"action": "type_into", "field": "이름", "text": f"나 {i}"}, {"action": "press_element", "text": "저장"}, {"action": "press_element", "text": "약관 동의"}]}, 15, check=lambda i: ("saved", f"나 {i}") in CAME)
        subprocess.Popen(["notepad.exe"]); await asyncio.sleep(3); await many("another window", "use_window", lambda i: {"title": "신청서" if i % 2 else "Notepad"}, 20); await many("type 20 letters", "type_text", {"text": "안녕하세요 반갑습니다 트리플이에요"}); await many("press ctrl+a", "press_key", {"keys": "ctrl+a"})
        await many("open a program that runs", "open_app", {"name": "메모장"}, 10)
        v = []
        for i in range(6): subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True); await asyncio.sleep(1); t = time.perf_counter(); await s.call_tool("open_app", {"name": "계산기"}); v.append(time.perf_counter() - t)
        told("open a program anew", v); await many("list a folder", "list_files", {"folder": "문서"}); print("MEMORY tools, after the work", uses(me))
asyncio.run(tools())
print("SPEED END", flush=True); os._exit(0)
