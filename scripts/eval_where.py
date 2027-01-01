"""Where the time of one call of a tool goes, in the server itself, and how a screen really moves after an action.   python eval_where.py parts|moves"""
import asyncio, collections, json, os, statistics, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
from eval_common import *
os.environ["TRIPLE_APP"] = "1"
SPENT, DEPTH, LOOKS = collections.defaultdict(float), threading.local(), []
def watch(owner, name, as_=None):
    real = getattr(owner, name); as_ = as_ or name
    def timed(*a, **k):
        t = time.perf_counter()
        try: return real(*a, **k)
        finally: SPENT[as_] += time.perf_counter() - t; SPENT["#" + as_] += 1
    setattr(owner, name, timed)
def make(server=True):
    from triple import mcp_server, screen, uia
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime
    def runtime(cfg):
        rt = build_default_runtime(cfg); rt.overlay.confirm = lambda *a, **k: True; rt.guard.wait_while_user_active = lambda on_pause=None: None; return rt
    if not server: return DirectTools(Config(live=True), runtime)
    s = mcp_server.create_server(Config(live=True), direct_factory=runtime, task_tools=False); d = s._triple_direct; d.rt
    for n in ("settle", "raw_screenshot", "screenshot", "names_in_front", "words_in_front", "take_note", "showed", "press_element", "scroll", "press_key", "open_app", "use_window", "do_steps", "type_into", "asks_to_save", "_approve_final", "_pick", "_wait_then_stopped"): watch(d, n)
    watch(mcp_server, "encode_image"); watch(screen, "changed_region"); watch(d.rt.screen, "signature"); watch(d.uia, "password_rects"); watch(d.uia, "invoke"); watch(d.uia, "elements_in_foreground")
    return s, d
async def parts():
    s, d = make(); url = serve(); chrome(url + "/"); await asyncio.sleep(8)
    async def many(name, tool, given, times=25, before=None):
        rows = []
        for i in range(times):
            if before: before(i); await asyncio.sleep(1.2)
            await asyncio.sleep(.25); SPENT.clear(); g = given(i) if callable(given) else given; t = time.perf_counter(); said = await s.call_tool(tool, g); rows.append((time.perf_counter() - t, dict(SPENT)))
        rows.sort(key=lambda r: r[0]); mid = rows[len(rows) // 3: -(len(rows) // 3) or None]
        keys = sorted({k for _, r in mid for k in r if k[0] != "#"}, key=lambda k: -statistics.mean(r.get(k, 0) for _, r in mid))
        print(f"PART|{name}|median {1000 * statistics.median(r[0] for r in rows):.0f}|" + "|".join(f"{k} {1000 * statistics.mean(r.get(k, 0) for _, r in mid):.0f} x{statistics.mean(r.get('#' + k, 0) for _, r in mid):.0f}" for k in keys if statistics.mean(r.get(k, 0) for _, r in mid) > .001), str(said)[:150].replace("\n", " "), flush=True)
    await many("picture", "screenshot", {}); await many("press", "press_element", {"text": "저장"}); await many("press far down", "press_element", lambda i: {"text": f"소식 {i * 6 + 5}번"})
    await many("press, and say", "press_element", {"text": "저장", "say_after": "됐어요"}); await many("tick, and say", "press_element", {"text": "약관 동의", "say_after": "됐어요"})
    await many("scroll", "scroll", lambda i: {"x": 400, "y": 500, "direction": "up" if i % 2 else "down"}); await many("key ctrl+a", "press_key", {"keys": "ctrl+a"}); await many("type_into", "type_into", lambda i: {"field": "이름", "text": f"김하늘 {i}"})
    await many("three steps", "do_steps", lambda i: {"steps": [{"action": "type_into", "field": "이름", "text": f"나 {i}"}, {"action": "press_element", "text": "저장"}, {"action": "press_element", "text": "약관 동의"}]}, 12)
    subprocess.Popen(["notepad.exe"]); await asyncio.sleep(3)
    await many("use_window", "use_window", lambda i: {"title": "신청서" if i % 2 else "Notepad"}, 12); await many("open_app running", "open_app", {"name": "메모장"}, 9)
    await many("open_app new", "open_app", {"name": "계산기"}, 6, before=lambda i: subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True))
    await many("calc press", "press_element", lambda i: {"text": ["Five", "Seven"][i % 2]}); await many("list", "list_elements", {})
def moves():
    """When the picture changes after an action: how long the silences between two changes are."""
    d = make(False); rt = d.rt; url = serve()
    slow = HEAD % "느린 쪽" + "<h1>느린 쪽</h1><button onclick=\"setTimeout(()=>{b.innerHTML='<h1 style=font-size:90px>왔다</h1>'},%d)\">가져오기 %d</button><div id=b></div>"
    PAGES["/menu"] = HEAD % "메뉴" + "<button onclick=\"m.style.maxHeight=m.style.maxHeight=='400px'?'0':'400px'\">펼치기</button><div id=m style='transition:max-height .35s;max-height:0;overflow:hidden;background:#cde;font-size:40px'>하나<br>둘<br>셋<br>넷<br>다섯</div><p><a href='/list'>목록으로</a>"
    PAGES["/list"] = HEAD % "목록" + "<h1>목록</h1><p><a href='/menu'>메뉴로</a></p><div id=l></div><script>for(let i=0;i<400;i++)l.insertAdjacentHTML('beforeend','<div style=\"display:inline-block;margin:4px;padding:20px;background:hsl('+i*9+',60%%,70%%)\">카드 '+i+'</div>')</script>".replace("%%", "%")
    def line(name, act, times=8, before=None, wait=2.5):
        for i in range(times):
            if before: before(i)
            time.sleep(1.5); sig = rt.screen.signature; last = sig(); t0 = time.perf_counter(); act(i); done = time.perf_counter() - t0; at, n = [], 0
            while (t := time.perf_counter() - t0) < wait:
                now = sig(); n += 1
                if now != last: at.append(round(1000 * t)); last = now
                time.sleep(.004)
            print("MOVE|" + json.dumps({"what": name, "acted": round(1000 * done), "looks": n, "at": at}, ensure_ascii=False), flush=True)
    chrome(url + "/menu"); time.sleep(8)
    line("fold", lambda i: d.press_element("펼치기")); line("link", lambda i: d.press_element("목록으로" if i % 2 == 0 else "메뉴로")); line("scroll", lambda i: d.scroll(400, 500, "down" if i % 2 == 0 else "up")); 
    line("new tab", lambda i: d.press_key("ctrl+t"), 5); line("closed tab", lambda i: d.press_key("ctrl+w"), 5); line("reload", lambda i: d.press_key("ctrl+r"), 5)
    subprocess.Popen(["notepad.exe"]); time.sleep(3)
    line("notepad menu", lambda i: d.press_element("File"), before=lambda i: d.press_key("esc")); d.press_key("esc"); line("notepad open", lambda i: d.press_key("ctrl+o"), 5, before=lambda i: d.press_key("esc")); d.press_key("esc")
    subprocess.Popen(["explorer.exe", r"C:\Windows"]); time.sleep(4)
    line("folder in", lambda i: d.press_key("alt+left" if i % 2 else "alt+up")); line("explorer menu", lambda i: d.press_key("shift+F10"), before=lambda i: d.press_key("esc")); d.press_key("esc")
    subprocess.Popen(["cmd", "/c", "start", "ms-settings:"]); time.sleep(6)
    line("settings page", lambda i: print("  ", str(d.press_element(["System", "Devices", "Personalization", "Apps"][i % 4]))[:100]), before=lambda i: d.press_key("alt+left"))
    line("start menu", lambda i: d.press_key("super"), 6); line("calculator", lambda i: d.open_app("계산기"), 5, before=lambda i: subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True), wait=3)
if sys.argv[1] == "parts": asyncio.run(parts())
else: moves()
print("WHERE END", flush=True); os._exit(0)
