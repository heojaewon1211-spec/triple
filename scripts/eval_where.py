"""Where the time of one call of a tool goes, in the server itself, and how a screen really moves after an action.   python eval_where.py parts|moves"""
import asyncio, collections, ctypes, json, os, statistics, subprocess, sys, tempfile, threading, time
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
def lag():
    """How long after the last change of the picture the names of the window in front still change."""
    d = make(False); rt = d.rt; url = serve(); from triple.screen import Screen
    PAGES["/list"] = HEAD % "목록" + "<h1>목록</h1><p><a href='/form'>양식으로</a></p><div id=l></div><script>for(let i=0;i<300;i++)l.insertAdjacentHTML('beforeend','<button style=\"margin:4px;padding:12px\">카드 '+i+'</button>')</script>"
    PAGES["/form"] = HEAD % "양식" + "<h1>양식</h1><p><a href='/list'>목록으로</a></p><p><button onclick=\"b.innerHTML='<h2>더 있어요</h2><label>아이디 <input value=abc></label><label>비밀번호 <input type=password value=abcd></label><button>들어가기</button>'\">더 보기</button><div id=b></div>" + "".join(f"<p><label>항목 {i} <input></label></p>" for i in range(60))
    def line(name, act, times=8, before=None, wait=2.0):
        for i in range(times):
            if before: before(i)
            time.sleep(1.5); stop, pics, reads = threading.Event(), [], []
            def look():
                s = Screen(); last = s.signature()
                while not stop.is_set():
                    t = time.perf_counter(); now = s.signature()
                    if now != last: pics.append(t); last = now
                    time.sleep(.005)
            def read(kind):
                while not stop.is_set():
                    t = time.perf_counter()
                    try: got = tuple(sorted((e.name, e.kind, e.rect) for e in d.uia.elements_in_foreground(states=True))) if kind else tuple(map(tuple, d.uia.password_rects()))
                    except Exception as e: got = repr(e)
                    reads.append((t, got, time.perf_counter() - t))
            ths = [threading.Thread(target=look), threading.Thread(target=read, args=(1,))]; [t.start() for t in ths]; time.sleep(.25); t0 = time.perf_counter(); act(i); time.sleep(wait); stop.set(); [t.join() for t in ths]
            end = reads[-1][1]; late = [t for t, got, _ in reads if got != end]; pics = [p for p in pics if p >= t0 - .01]
            print("LAG|" + json.dumps({"what": name, "last picture": round(1000 * (pics[-1] - t0)) if pics else None, "last old names": round(1000 * (late[-1] - t0)) if late else None, "read ms": round(1000 * statistics.median(r[2] for r in reads)), "names": len(end)}, ensure_ascii=False), flush=True)
    chrome(url + "/list"); time.sleep(8)
    line("link", lambda i: d.press_element("양식으로" if i % 2 == 0 else "목록으로"), 10); d.press_element("양식으로"); 
    line("more", lambda i: d.press_element("더 보기"), 6, before=lambda i: d.press_key("ctrl+r")); line("scroll", lambda i: d.scroll(400, 500, "down" if i % 2 == 0 else "up")); line("new tab", lambda i: d.press_key("ctrl+t"), 4); line("closed tab", lambda i: d.press_key("ctrl+w"), 4)
    subprocess.Popen(["notepad.exe"]); time.sleep(3)
    line("notepad menu", lambda i: d.press_element("File"), 5, before=lambda i: d.press_key("esc")); d.press_key("esc"); line("notepad open", lambda i: d.press_key("ctrl+o"), 4, before=lambda i: d.press_key("esc")); d.press_key("esc")
    subprocess.Popen(["explorer.exe", r"C:\Windows"]); time.sleep(4); line("folder", lambda i: d.press_key("alt+left" if i % 2 else "alt+up")); line("explorer menu", lambda i: d.press_key("shift+F10"), 4, before=lambda i: d.press_key("esc")); d.press_key("esc")
    subprocess.Popen(["cmd", "/c", "start", "ms-settings:"]); time.sleep(6); line("settings page", lambda i: d.press_element(["System", "Devices", "Personalization", "Apps"][i % 4]), before=lambda i: d.press_key("alt+left"))
    line("calculator", lambda i: d.open_app("계산기"), 4, before=lambda i: subprocess.run(["taskkill", "/f", "/im", "CalculatorApp.exe"], capture_output=True))
def rest():
    """What the window does while nobody uses it, and what its start is made of."""
    import psutil, re
    env = {**os.environ, "APPDATA": tempfile.mkdtemp()}
    for n in range(3):
        p = subprocess.Popen([sys.executable, "-m", "triple", "app"], env=env); until(lambda: title() == "Triple" or "Triple" in titles(), 60, .02); time.sleep(6)
        if n < 2: subprocess.run(["taskkill", "/f", "/t", "/pid", str(p.pid)], capture_output=True); time.sleep(1)
    time.sleep(40); all_ = [psutil.Process(p.pid), *psutil.Process(p.pid).children(recursive=True)]; was = {q.pid: sum(q.cpu_times()[:2]) for q in all_}; time.sleep(60)
    for q in all_: print(f"REST|{q.name()}|{100 * (sum(q.cpu_times()[:2]) - was[q.pid]) / 60:.2f} %|switches {q.num_ctx_switches().voluntary}|{' '.join(q.cmdline())[:160]}", flush=True)
    own = next(q for q in all_ if "python" in q.name() and "triple" in " ".join(q.cmdline())) ; mine = [q for q in all_ if "python" in q.name()]
    for q in mine: subprocess.run(["py-spy", "record", "-p", str(q.pid), "-d", "30", "-r", "250", "-f", "raw", "-o", f"rest{q.pid}.txt", "-t"], capture_output=True); subprocess.run(["py-spy", "dump", "-p", str(q.pid)])
    for q in mine:
        try: rows = [l.rsplit(" ", 1) for l in open(f"rest{q.pid}.txt", encoding="utf-8")]
        except OSError: continue
        for st, n in sorted(rows, key=lambda r: -int(r[1]))[:25]: print("STACK", q.pid, n.strip(), " < ".join(st.split(";")[::-1][:6])[:300], flush=True)
    subprocess.run(["taskkill", "/f", "/t", "/pid", str(p.pid)], capture_output=True); time.sleep(1)
    for n in range(2):
        q = subprocess.Popen(["py-spy", "record", "-d", "3", "-r", "500", "-f", "raw", "-o", "start.txt", "-t", "--idle", "--", sys.executable, "-m", "triple", "app"], env=env); q.wait(60); subprocess.run(["taskkill", "/f", "/im", "msedgewebview2.exe"], capture_output=True); time.sleep(1)
    tot = collections.Counter()
    for l in open("start.txt", encoding="utf-8"):
        st, n = l.rsplit(" ", 1); fr = st.split(";")
        if "MainThread" in fr[0] or True:
            for k in range(1, min(len(fr), 14)): tot[" > ".join(re.sub(r"\(.*[\\/]", "(", f) for f in fr[max(0, k - 2):k + 1])] += int(n)
    for k, n in tot.most_common(70): print("START", n * 2, "ms", k[:230])
async def late():
    """After a scroll: are the places told and the black box over a password right in the picture that goes back?"""
    import base64, io, re
    from PIL import Image
    s, d = make(); url = serve()
    PAGES["/pw"] = HEAD % "가입" + "<style>#p{background:#f0f;color:#f0f;width:500px;height:60px;border:0}</style><h1>가입</h1><button onclick=\"t.style.height=(t.offsetHeight>50?0:260)+'px'\">펼치기</button><div id=t style='height:0;overflow:hidden;background:#cde'>여기</div>" + "".join(f"<p><button>위 {i}</button></p>" for i in range(4)) + "<p><label>비밀번호 <input id=p type=password value=abcdefgh></label></p>" + "".join(f"<p><button>아래 {i}</button></p>" for i in range(60))
    exe = sys.argv[2] if len(sys.argv) > 2 else "chrome"
    if exe == "chrome": subprocess.Popen([str(Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\late", "--enable-smooth-scrolling", "--window-size=1200,900", "--window-position=10,10", url + "/pw"])
    else: subprocess.Popen([r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "--no-first-run", f"--user-data-dir={os.environ['TEMP']}\\edge", "--enable-smooth-scrolling", "--window-size=1200,900", "--window-position=10,10", url + "/pw"])
    await asyncio.sleep(9)
    def places(text): return {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"^(.+?) \((?:Button|Edit|Hyperlink).*?at \((-?\d+), (-?\d+)\)$", text, re.M)}
    def pink(img): return sum(1 for r, g, b in img.convert("RGB").resize((img.width // 4, img.height // 4)).getdata() if r > 200 and g < 70 and b > 200)
    print("FIRSTPIC| pink in the raw picture", pink(d.rt.screen.screenshot()), "| in the first one for Claude", pink(d.screenshot()), "| in the next", pink(d.screenshot()), flush=True)
    for what, tool, given in (("scroll", "scroll", lambda i: {"x": 400, "y": 500, "direction": "down" if i % 2 == 0 else "up", "amount": 1 + i % 3 // 2}), ("unfold", "press_element", lambda i: {"text": "펼치기"})):
        for i in range(14):
            await asyncio.sleep(1.5); t = time.perf_counter(); r = (await s.call_tool(tool, given(i))); took = time.perf_counter() - t
            text = "\n".join(c.text for c in r.content if c.type == "text"); pic = next((c for c in r.content if c.type == "image"), None); shown = pink(Image.open(io.BytesIO(base64.b64decode(pic.data)))) if pic else None
            told, el = places(text), next((e for e in d.uia.elements_in_foreground(states=True) if e.name == "아래 0"), None)
            await asyncio.sleep(1.2); true = places(d.names_in_front(400)); off = [abs(told[k][1] - true[k][1]) for k in told if k in true]
            print("LATE|" + json.dumps({"what": what, "ms": round(1000 * took), "pink shown": shown, "told": len(told), "wrong places": sum(o > 3 for o in off), "most off": max(off, default=0)}, ensure_ascii=False), flush=True)
    for what in ("scroll", "unfold"):
        for i in range(8):
            time.sleep(1.5); el = next(e for e in d.uia.elements_in_foreground() if e.name == "아래 0"); was = el.handle.BoundingRectangle.top; sig = d.rt.screen.signature; last = sig(); t = time.perf_counter()
            d.scroll(400, 500, "down" if i % 2 == 0 else "up", 1) if what == "scroll" else d.press_element("펼치기"); acted = time.perf_counter() - t; drawn = moved = None
            while time.perf_counter() - t < 1.5 and not (drawn and moved):
                if not drawn and sig() != last: drawn = time.perf_counter() - t
                if not moved and el.handle.BoundingRectangle.top != was: moved = time.perf_counter() - t
                time.sleep(.02)
            print("WHEN|", what, "acted", round(1000 * acted), "drawn", drawn and round(1000 * drawn), "its place follows", moved and round(1000 * moved), flush=True)
def wheel(delta):
    ctypes.windll.user32.mouse_event(0x0800, 0, 0, delta & 0xFFFFFFFF, 0)
def scrolls():
    """How long the places a browser tells lag behind its picture after a scroll, by the way it is scrolled."""
    d = make(False); rt = d.rt; url = serve(); smooth = sys.argv[3] == "smooth"; exe = {"chrome": Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe", "edge": Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")}[sys.argv[2]]
    PAGES["/pw"] = HEAD % "가입" + "<style>#p{background:#f0f;color:#f0f;width:500px;height:60px;border:0}</style><h1>가입</h1>" + "".join(f"<p><button>위 {i}</button></p>" for i in range(14)) + "<p><label>비밀번호 <input id=p type=password value=abcdefgh></label></p>" + "".join(f"<p><button>아래 {i}</button></p>" for i in range(60))
    subprocess.Popen([str(exe), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\{sys.argv[2]}", "--enable-smooth-scrolling" if smooth else "--disable-smooth-scrolling", "--window-size=1200,900", "--window-position=10,10", url + "/pw"])
    until(lambda: "가입" in title(), 40, .01); t = time.perf_counter(); n = 0
    while not (got := d.uia.password_rects()) and time.perf_counter() - t < 8: n += 1; time.sleep(.03)
    print("FIRST|the password is known after", round(1000 * (time.perf_counter() - t)), "ms,", n, "looks before had none", got, flush=True); time.sleep(4)
    read = lambda: tuple((e.name, e.rect[1]) for e in d.uia.elements_in_foreground(states=True) if e.name[:2] in ("위 ", "아래"))
    def notches(k): 
        for _ in range(abs(k)): wheel(120 if k > 0 else -120); time.sleep(.01)
    ways = {"Triple now": lambda k: d.scroll(400, 500, "up" if k > 0 else "down", abs(k)), "one event": lambda k: (ctypes.windll.user32.SetCursorPos(400, 500), wheel(120 * k)), "notches": lambda k: (ctypes.windll.user32.SetCursorPos(400, 500), notches(k)),
            "one event, and the point asked": lambda k: (ctypes.windll.user32.SetCursorPos(400, 500), wheel(120 * k))}
    for way, act in ways.items():
        for i in range(7):
            time.sleep(1.3); sig = rt.screen.signature; last = sig(); was = read(); t = time.perf_counter(); act(-3 if i % 2 == 0 else 3); acted = time.perf_counter() - t; pic, seen = None, []
            while (now := time.perf_counter() - t) < 1.3:
                s = sig()
                if s != last: pic, last = time.perf_counter() - t, s
                if "asked" in way: d.uia.element_at(400, 500)
                at = time.perf_counter() - t; got = read(); seen.append((at, got)); time.sleep(.06)
            true = seen[-1][1]; late = [a for a, g in seen if g != true]; print("SCROLL|" + json.dumps({"way": way, "acted": round(1000 * acted), "last picture": pic and round(1000 * pic), "last wrong places": round(1000 * late[-1]) if late else None, "looks": len(seen), "moved": was != true}, ensure_ascii=False), flush=True)
def asked():
    """How soon after it was asked what is at a point does a page tell the right places?"""
    d = make(False); rt = d.rt; url = serve(); smooth = sys.argv[3] == "smooth"; exe = {"chrome": Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe", "edge": Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")}[sys.argv[2]]
    PAGES["/pw"] = HEAD % "가입" + "<style>#p{background:#f0f;width:500px;height:60px;border:0}</style><h1>가입</h1>" + "".join(f"<p><button>위 {i}</button></p>" for i in range(14)) + "<p><label>비밀번호 <input id=p type=password value=abcdefgh></label></p>" + "".join(f"<p><button>아래 {i}</button></p>" for i in range(60))
    for n in range(4):
        p = subprocess.Popen([str(exe), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\{sys.argv[2]}{n}", "--enable-smooth-scrolling" if smooth else "--disable-smooth-scrolling", "--window-size=1200,900", "--window-position=10,10", url + "/pw"])
        until(lambda: "가입" in title(), 40, .01); time.sleep([0, .3, 1, 4][n]); t = time.perf_counter(); tries = []
        while time.perf_counter() - t < 6:
            a = time.perf_counter(); got = d.uia.password_rects(); tries.append((round(1000 * (a - t)), round(1000 * (time.perf_counter() - a)), len(got), d.uia.page_told()))
            if got: break
            time.sleep(.02)
        print("FIRST|", tries[:3], "...", tries[-1], flush=True)
        if n < 3: subprocess.run(["taskkill", "/f", "/im", exe.name], capture_output=True); time.sleep(1)
    time.sleep(3); el = next(e for e in d.uia.elements_in_foreground() if e.name == "아래 30"); u = ctypes.windll.user32
    names = lambda: tuple(e.rect[1] for e in d.uia.elements_in_foreground(states=True) if e.name[:2] in ("위 ", "아래"))
    for way in ("one ask", "ask at once and after", "none"):
        for i in range(7):
            time.sleep(1.5); u.SetCursorPos(400, 500); t = time.perf_counter(); wheel(-360 if i % 2 == 0 else 360)
            if way == "ask at once and after": time.sleep(.06); d.uia.element_at(400, 500)
            time.sleep(.3); a = time.perf_counter()
            if way != "none": d.uia.element_at(400, 500)
            b = time.perf_counter(); first = names(); c = time.perf_counter(); seen = []
            while time.perf_counter() - c < .8: seen.append((time.perf_counter() - a, el.handle.BoundingRectangle.top)); time.sleep(.002)
            end = seen[-1][1]; late = [x for x, v in seen if v != end]; print("ASKED|" + json.dumps({"way": way, "the ask took": round(1000 * (b - a)), "names read right after were right": first == names(), "one place wrong until": round(1000 * late[-1]) if late else 0}), flush=True)
async def guards():
    """On a real browser: a bank's window is hidden until the user says yes, an address that takes something along and a file for a page are asked about."""
    import base64, io
    from PIL import Image
    s, d = make(); url = serve(); cards, yes = [], [False]
    d._ask_user = lambda card, *a, **k: cards.append(card) or yes[0]
    HIDE = "<style>#p{background:#f0f;width:500px;height:160px}</style>"
    PAGES["/bank"] = HEAD % "신한은행 | 이체" + HIDE + "<h1>잔액 1,234,567원</h1><div id=p></div><button>이체하기</button>"
    PAGES["/file"] = HEAD % "자료실" + HIDE + "<h1>자료실</h1><div id=p></div><p><input type=file aria-label='파일 고르기'></p>"
    exe = {"chrome": Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe", "edge": Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")}[sys.argv[2]]
    def show(path): subprocess.Popen([str(exe), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\guards", "--window-size=1200,900", "--window-position=10,10", url + path])
    def pink(img): return sum(1 for r, g, b in img.convert("RGB").resize((img.width // 4, img.height // 4)).getdata() if r > 200 and g < 70 and b > 200)
    async def use(tool, **given):
        t = time.perf_counter(); r = await s.call_tool(tool, given); ms = round(1000 * (time.perf_counter() - t)); pic = next((c for c in r.content if c.type == "image"), None)
        return " ".join(c.text for c in r.content if c.type == "text"), pink(Image.open(io.BytesIO(base64.b64decode(pic.data)))) if pic else None, ms
    def say(what, ok, more=""): print(f"GUARD|{'ok ' if ok else 'BAD'}|{what}|{str(more)[:300]}", flush=True)
    show("/bank"); await asyncio.sleep(10)
    told, seen, ms = await use("screenshot"); say("bank hidden in the picture", seen == 0 and "1,234" not in told and "private" in told.lower(), (seen, ms, told[:160], d._front_app(), d._title())); say("one card", len(cards) == 1, cards)
    for tool, given in (("list_elements", {}), ("read_page", {}), ("find_element", {"text": "이체"})):
        told, *_ = await use(tool, **given); say(f"bank untold by {tool}", "이체하기" not in told and "1,234" not in told, told[:120])
    told, seen, _ = await use("press_element", text="이체하기"); say("no press in a bank", told.startswith("Blocked"), told[:90])
    d._banks = {}; yes[0] = True; told, seen, _ = await use("screenshot"); say("shown after a yes", seen > 500 and "이체하기" in told, (seen, told[:200]))
    yes[0] = False; d._banks = {}; show("/file"); await asyncio.sleep(4); cards.clear()
    told, seen, _ = await use("screenshot"); say("another tab is as ever", seen > 500 and not cards, (seen, d._title()))
    bad = "evil.example/c?m=minsu@example.com"
    await use("press_key", keys="ctrl+l"); told, *_ = await use("type_text", text=bad); told2, *_ = await use("press_key", keys="Return"); f = d._focused()
    say("address asked at Enter", told2.startswith("The user declined") and len(cards) == 1, (told2[:90], cards, f and (f.name, f.kind), d.uia.text_before_caret(200)))
    cards.clear(); await use("press_key", keys="ctrl+l"); told, *_ = await use("type_text", text=bad + "\n"); say("address asked when typed with Enter", told.startswith("The user declined") and len(cards) == 1, (told[:90], cards))
    cards.clear(); await use("press_key", keys="ctrl+l"); told, *_ = await use("type_text", text=url.split("//")[1] + "/file\n"); say("an ordinary address is not asked about", told.startswith("OK") and not cards, (told[:90], cards)); await asyncio.sleep(2)
    (Path.home() / "Documents" / "secret.txt").write_text("x"); cards.clear()
    told, *_ = await use("press_element", text="파일 고르기"); await asyncio.sleep(3); title = d._title(); say("the file box is there", title in ("Open", "열기"), (told[:120], title, d._front_app()))
    print("THERE|", [(e.name, e.kind, e.state[:30]) for e in d._with_states() if e.kind in ("Edit", "ComboBox", "Button", "SplitButton") and e.name][:30], flush=True)
    told, *_ = await use("type_text", text=str(Path.home() / "Documents" / "secret.txt")); told2, *_ = await use("press_key", keys="Return"); say("a file asked about at Enter", told2.startswith("The user declined") and len(cards) == 1, (told2[:90], cards))
    cards.clear(); told, *_ = await use("press_element", text="Open"); say("a file asked about at Open", told.startswith("The user declined") and len(cards) == 1, (told[:120], cards))
    yes[0] = True; told, *_ = await use("press_key", keys="Return"); await asyncio.sleep(2); say("given after a yes", d._title() not in ("Open", "열기"), (told[:90], d._title()))
if sys.argv[1] in ("parts", "late", "guards"): asyncio.run({"parts": parts, "late": late, "guards": guards}[sys.argv[1]]())
else: {"moves": moves, "lag": lag, "rest": rest, "scrolls": scrolls, "asked": asked}[sys.argv[1]]()
print("WHERE END", flush=True); os._exit(0)
