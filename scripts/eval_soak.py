"""Hours of work for the installed Triple 2.10.0. python eval_soak.py tools|app|idle|ears MINUTES"""
import asyncio, collections, json, os, random, re, statistics, subprocess, sys, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from eval_common import *
sys.stdout.reconfigure(encoding="utf-8")
WHAT, MINUTES = sys.argv[1], float(sys.argv[2])
HERE = Path(__file__).parent; DOCS = Path.home() / "Documents"; DOWN = Path.home() / "Downloads"
for d in (DOCS, DOWN): d.mkdir(exist_ok=True)

async def tools():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    import psutil
    url = serve(); chrome(url + "/"); await asyncio.sleep(8)
    params = StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--live"], env=dict(os.environ))
    finger = Finger(); finger.start()
    took, bad, done, rows = collections.defaultdict(list), [], collections.Counter(), []
    async with stdio_client(params, errlog=open("soak-err.log", "w", encoding="utf-8")) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        server = next(p.pid for p in psutil.Process().children(recursive=True) if "triple" in " ".join(p.cmdline()))
        began = last = time.time(); n = 0
        async def call(tool, **given):
            t = time.perf_counter()
            res = await asyncio.wait_for(s.call_tool(tool, given), 120)
            took[tool].append((time.time() - began, time.perf_counter() - t))
            return " ".join(getattr(c, "text", "") for c in res.content)
        def right(what, ok, detail=""):
            done[what] += 1
            if not ok: bad.append((round((time.time() - began) / 60, 1), what, str(detail)[:200])); print("BAD", bad[-1], flush=True)
        async def heard(k, v, sec=4):
            end = time.perf_counter() + sec
            while time.perf_counter() < end:
                if (k, v) in CAME: return True
                await asyncio.sleep(0.03)
            return False
        subprocess.Popen(["notepad.exe"]); await asyncio.sleep(3)
        while time.time() - began < MINUTES * 60:
            n += 1; CAME.clear()
            try:
                said = await call("use_window", title="신청서"); right("window", "신청서" in title(), said)
                name = f"김하늘 {n}"
                said = await call("type_into", field="이름", text=name); right("field", await heard("name", name), said)
                said = await call("press_element", text="저장"); right("button", await heard("saved", name), said)
                k = random.randrange(1, 200); said = await call("press_element", text=f"소식 {k}번"); right("link far down", await heard("item", str(k)), said)
                said = await call("list_elements"); right("list", "소식" in said or "약관 동의" in said, said[:100])
                said = await call("screenshot"); right("picture", not said.lower().startswith("error"), said)
                said = await call("scroll", x=500, y=500, direction="up", amount=20)
                said = await call("use_window", title="Notepad"); right("window", "otepad" in title(), said)
                await call("press_key", keys="ctrl+a"); text = f"{n}번째 줄 가나다 ABC"
                await call("type_text", text=text); said = await call("read_page"); right("text", text in said, said[:150])
                p = DOWN / f"옮길 {n}.txt"; p.write_text(str(n), encoding="utf-8"); (DOCS / "모음").mkdir(exist_ok=True)
                said = await call("move_files", moves=[{"from": f"다운로드/옮길 {n}.txt", "to": "문서/모음"}]); right("file moved", (DOCS / "모음" / p.name).exists() and not p.exists(), said)
                said = await call("undo_files"); right("file back", p.exists(), said); p.unlink(missing_ok=True)
                if n % 5 == 0:
                    said = await call("write_sheet", file="문서/장시간.xlsx", start=f"A{n // 5}", rows=[[n, name]]); said = await call("read_sheet", file="문서/장시간.xlsx", cells=f"A{n // 5}:B{n // 5}"); right("sheet", name in said, said)
                if n % 25 == 0:
                    said = await call("open_app", name="계산기"); right("program opened", any(t in ("Calculator", "계산기") for t in titles()), said)
                    said = await call("close_program" if False else "press_key", keys="alt+F4") if False else ""; subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True); subprocess.run(["taskkill", "/f", "/im", "win32calc.exe"], capture_output=True)
                if n % 40 == 0:
                    finger.yes = False; await call("use_window", title="신청서"); said = await call("press_element", text="보내기"); finger.yes = True; right("not sent without a yes", ("sent", "1") not in CAME, said)
            except Exception as exc:
                right("cycle", False, f"{type(exc).__name__}: {exc}"); traceback.print_exc(limit=2)
                if not psutil.pid_exists(server): print("THE SERVER IS GONE", flush=True); break
            if time.time() - last >= 60:
                last = time.time(); u = {**uses(server), "t": last - began, "cycles": n, "bad": len(bad)}; rows.append(u)
                if len(rows) % 5 == 1: print("AT", json.dumps(u), flush=True)
        print(f"\nSOAK tools: {n} rounds in {(time.time() - began) / 60:.0f} min, {sum(done.values())} checks, {len(bad)} wrong, server alive {psutil.pid_exists(server)}")
        print("cards pressed by the pretend user", finger.cards, "seen", finger.seen); print("checks", dict(done)); print("wrong by kind", dict(collections.Counter(b[1] for b in bad)))
        told(rows, "tools")
        for tool, v in sorted(took.items()):
            a = [s for t, s in v if t < 900]; b = [s for t, s in v if t > MINUTES * 60 - 900]; every = sorted(s for _, s in v)
            print(f"TIME {tool}: {len(v)} calls, median {1000 * statistics.median(every):.0f} ms, 95% {1000 * every[int(.95 * (len(every) - 1))]:.0f} ms, slowest {every[-1]:.2f} s; first 15 min {1000 * statistics.median(a or [0]):.0f}, last 15 min {1000 * statistics.median(b or [0]):.0f}")

def watched(args, name, until_over, env=None, stdin=None):
    import psutil
    p = subprocess.Popen(args, env=env, stdin=stdin, stdout=None if stdin is None else subprocess.PIPE, encoding="utf-8" if stdin is not None else None, cwd=str(HERE))
    began, rows = time.time(), []
    def sample():
        while p.poll() is None and not over.is_set():
            rows.append({**uses(p.pid), "t": time.time() - began})
            if len(rows) % 10 == 1: print("AT", name, json.dumps(rows[-1]), flush=True)
            over.wait(60)
    over = threading.Event(); t = threading.Thread(target=sample); t.start()
    until_over(p, began); over.set(); t.join(5)
    if rows: told(rows, name)
    return p, rows

def idle():
    """As on a PC where nobody asks anything: the window beside the clock, and Triple's tools as the Claude app starts them."""
    import psutil
    tools = subprocess.Popen([PY, "-I", "-m", "triple", "mcp", "--live"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    more = []
    def wait(p, began):
        while time.time() - began < MINUTES * 60 and p.poll() is None:
            time.sleep(60); more.append({**uses(tools.pid), "t": time.time() - began})
        print("alive after", round((time.time() - began) / 60), "min:", p.poll() is None, tools.poll() is None)
        t = time.perf_counter(); r = subprocess.run([PY, "-I", "-m", "triple", "app"], timeout=60)
        print("started again: comes to the front", bool(until(lambda: title() == "Triple", 10)), title(), r.returncode, f"{time.perf_counter() - t:.1f} s", flush=True)
    p, _ = watched([PY.replace("python.exe", "pythonw.exe"), "-I", "-m", "triple", "app"], "window at rest", wait)
    told(more, "tools at rest"); tools.kill(); p.kill()

def app():
    def wait(p, began):
        try: p.wait(MINUTES * 60 + 300)
        except subprocess.TimeoutExpired: print("THE WINDOW HANGS")
        print("window ended with", p.poll())
    watched([PY, "-I", str(HERE / "eval_soak_app.py"), str(MINUTES)], "window at work", wait)

def ears():
    import random
    said, wrong = [], []
    def talk(p, began):
        for c in ("fast on", "talk on"): p.stdin.write(c + "\n"); p.stdin.flush()
        def read():
            for line in p.stdout:
                try: e = json.loads(line)
                except ValueError: print("LINE", line[:200]); continue
                if e.get("event") in ("heard", "acted", "error", "hangup", "gone", "state", "early") or "says" in e: said.append((time.time() - began, e))
                if e.get("event") in ("error", "hangup"): print("EVENT", round((time.time() - began) / 60, 1), line[:300], flush=True)
                if e.get("event") == "hangup": p.stdin.write("talk on\n"); p.stdin.flush()
        threading.Thread(target=read, daemon=True).start()
        while time.time() - began < MINUTES * 60 and p.poll() is None: time.sleep(5)
        print("ears alive", p.poll() is None)
        try: p.stdin.write("quit\n"); p.stdin.flush(); p.wait(20)
        except Exception as exc: print("quit:", type(exc).__name__, exc); p.kill()
    p, _ = watched([PY, "-I", str(HERE / "eval_soak_ears.py")], "ears", talk, stdin=subprocess.PIPE)
    spoke = json.loads((HERE / "spoken.json").read_text(encoding="utf-8")) if (HERE / "spoken.json").exists() else []
    kinds = collections.Counter(e.get("event") for _, e in said); print("events", dict(kinds), "sentences spoken", len(spoke))
    heard = [(t, e.get("said") or e.get("text")) for t, e in said if e.get("event") in ("heard", "acted")]
    for part in range(4):
        a, b = part * MINUTES * 15, (part + 1) * MINUTES * 15
        print(f"QUARTER {part + 1}: spoken {sum(a <= x[0] < b for x in spoke)}, came through {sum(a <= x[0] < b for x in heard)}")
    for t, x in heard[:6] + heard[-6:]: print("  ", round(t), x)

if __name__ == "__main__":
    asyncio.run(tools()) if WHAT == "tools" else globals()[WHAT]()
