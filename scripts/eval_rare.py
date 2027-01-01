"""What goes wrong once in thousands: a press that does not arrive, words read before all of them are there. python eval_rare.py button|flip|text MINUTES"""
import asyncio, json, os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import eval_common as E
from eval_common import *
sys.stdout.reconfigure(encoding="utf-8")
WHAT, MINUTES = sys.argv[1], float(sys.argv[2])
# the page itself also counts: a press that arrived and a message that was lost on the way are two things
E.PAGES["/"] = E.SOAK.replace("const did=(k,v='1')=>fetch('/did?'+new URLSearchParams({k,v}))",
    "let pressed=0,lost=0;const did=(k,v='1')=>{if(k=='saved')pressed++;fetch('/did?'+new URLSearchParams({k,v})).catch(e=>{lost++;show()});show()};const show=()=>document.getElementById('c').textContent='눌림 '+pressed+' 잃음 '+lost").replace("<h1>신청서</h1>", "<h1>신청서</h1><p id=c>눌림 0 잃음 0</p>")
async def main():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    url = serve()
    if WHAT != "text": chrome(url + "/"); await asyncio.sleep(8)
    if WHAT != "button": subprocess.Popen(["notepad.exe"]); await asyncio.sleep(3)
    params = StdioServerParameters(command=sys.executable, args=["-m", "triple", "mcp", "--live"], env=dict(os.environ))
    async with stdio_client(params, errlog=open("rare-err.log", "w", encoding="utf-8")) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        async def call(tool, **given):
            res = await asyncio.wait_for(s.call_tool(tool, given), 120); return " ".join(getattr(c, "text", "") for c in res.content)
        async def heard(k, v, sec=4):
            end = time.perf_counter() + sec
            while time.perf_counter() < end:
                if (k, v) in CAME: return True
                await asyncio.sleep(0.02)
            return False
        began, n, bad, pressed = time.time(), 0, 0, 0
        await call("use_window", title="Notepad" if WHAT == "text" else "신청서")
        while time.time() - began < MINUTES * 60:
            n += 1; CAME.clear()
            if WHAT == "text":
                if n % 40 == 1: await call("press_key", keys="ctrl+a")
                text = f" {n}번째 줄 가나다 ABC"; await call("type_text", text=text); t = time.perf_counter(); said = await call("read_page"); took = time.perf_counter() - t
                if text.strip() not in said:
                    bad += 1; after = []
                    for _ in range(20):
                        again = await call("read_page"); after.append(text.strip() in again)
                        if after[-1]: break
                    print(f"BAD|{n}|{text}|{said[-60:]!r}|read after {1000 * took:.0f} ms, there after {len(after)} more looks {after[-1]}", flush=True)
                continue
            if WHAT == "flip":
                await call("use_window", title="Notepad"); await call("press_key", keys="ctrl+a"); await call("type_text", text=f"{n}"); await call("use_window", title="신청서")
            name = f"김하늘 {n}"; told = await call("type_into", field="이름", text=name); named = await heard("name", name); t = time.perf_counter()
            said = await call("press_element", text="저장"); took = time.perf_counter() - t; came = await heard("saved", name)
            if named and came: pressed += 1; continue
            bad += 1; page = await call("read_page"); late = await heard("saved", name, 8)
            print(f"BAD|{n}|{(time.time() - began) / 60:.1f} min|typed {told[:60]!r} heard {named}|pressed heard {came} late {late} in {took:.2f} s|{said[:300]!r}|front {title()!r}|right so far {pressed}|page {[x for x in page.splitlines() if '눌림' in x]}|came {CAME[-4:]}", flush=True)
        print(f"RARE|{WHAT}|{bad} wrong of {n} in {(time.time() - began) / 60:.0f} min", flush=True)
asyncio.run(main()); sys.stdout.flush(); os._exit(0)
