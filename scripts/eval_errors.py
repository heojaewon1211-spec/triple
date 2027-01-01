"""What goes wrong on real PCs, done to the installed Triple 2.10.0.   python eval_errors.py broken|fuzz|clash|claude   (this Python has psutil and mcp)"""
import asyncio, collections, ctypes, json, os, random, re, shutil, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
from eval_common import *
import psutil
WHAT, HERE, ROWS = sys.argv[1], Path(__file__).parent, []
HOME = Path.home(); DOCS, DOWN = HOME / "Documents", HOME / "Downloads"
for d in (DOCS, DOWN): d.mkdir(exist_ok=True)
def row(kind, name, ok, detail=""):
    ROWS.append((kind, bool(ok))); print(f"ERR|{kind}|{name}|{'PASS' if ok else 'FAIL'}|{str(detail)[:360]!r}", flush=True)
def guarded(kind, name, fn):
    try: got = fn(); ok, detail = got if isinstance(got, tuple) else (got, ""); row(kind, name, ok, detail)
    except BaseException as exc: row(kind, name, False, f"!! {type(exc).__name__}: {exc} @ {traceback.extract_tb(exc.__traceback__)[-1].lineno}")
def family(pid):
    try: p = psutil.Process(pid); return [p, *p.children(recursive=True)]
    except psutil.Error: return []
def end(p):
    for q in reversed(family(p.pid)):
        try: q.kill()
        except psutil.Error: pass
def triples(): return [p for p in psutil.process_iter(["cmdline"]) if "triple" in " ".join(p.info["cmdline"] or []) and "eval_" not in " ".join(p.info["cmdline"] or []) and "python" in p.name().lower()]

LOAD = """import sys, json; sys.stdout.reconfigure(encoding="utf-8")
from triple.memory import Memory; from triple.learn import Skills; from triple.schedule import Schedules; from triple.reminders import Reminders; from triple.deeds import Deeds; from triple.config import load_config
from triple.app import Chats
from triple import misheard, nudges, assistant, steps, apps
import datetime as dt
out = {}
def t(name, fn):
    try: fn(); out[name] = "ok"
    except Exception as exc: out[name] = f"{type(exc).__name__}: {exc}"[:160]
t("memory", lambda: (Memory().facts(), Memory().remember("새 기억")))
t("skills", lambda: (Skills().all(), Skills().save("새 일", [{"action": "tool", "tool": "open_app", "given": {"name": "메모장"}}])))
t("schedules", lambda: Schedules().all()); t("reminders", lambda: (Reminders().all(), Reminders().add(dt.datetime.now() + dt.timedelta(hours=1), "약")))
t("deeds", lambda: (Deeds().all(), Deeds().add("보내기", "보내기", "x.exe", [("a", "b")]))); t("chats", lambda: (Chats().all(), Chats().save({**Chats.new(), "messages": [{"role": "user", "text": "가"}]})))
t("assistant", lambda: assistant.for_claude()); t("config", lambda: load_config())
print("RESULT" + json.dumps(out, ensure_ascii=False))"""
def broken():
    base = Path(tempfile.mkdtemp()); good = base / "good"; env = {**os.environ, "APPDATA": str(good), "PYTHONIOENCODING": "utf-8"}
    def load(folder): r = subprocess.run([PY, "-I", "-c", LOAD], env={**env, "APPDATA": str(folder)}, capture_output=True, timeout=120); s = r.stdout.decode("utf-8", "replace"); return json.loads(s.split("RESULT")[1]) if "RESULT" in s else {"start": r.stderr.decode("utf-8", "replace")[-300:]}
    first = load(good); row("damaged files", "처음 시작(파일 없음)", all(v == "ok" for v in first.values()), first); print("files", sorted(str(p.relative_to(good)) for p in good.rglob("*") if p.is_file()))
    names = ["memory.json", "skills.json", "schedules.json", "reminders.json", "deeds.jsonl", "assistant.json", "config.toml"]
    hurt = {"빈 파일": b"", "반쯤 잘림": None, "엉뚱한 글": "이건 json이 아니에요 {{{".encode(), "다른 모양": b'"text"', "목록 속 이상한 것": b'[1, null, {"x": 2}]', "0으로 채워짐(전원 꺼짐)": b"\0" * 400, "옛 한글 인코딩": "{\"가\": \"나\"}".encode("cp949"), "BOM": None}
    for how, body in hurt.items():
        bad = []
        for n in names:
            f = base / "x"; shutil.rmtree(f, ignore_errors=True); shutil.copytree(good, f); p = f / "triple" / n
            old = p.read_bytes() if p.exists() else b'live = true\n'
            p.write_bytes(old[:len(old) // 2] if how == "반쯤 잘림" else b"\xef\xbb\xbf" + old if how == "BOM" else body); got = load(f)
            wrong = {k: v for k, v in got.items() if v != "ok"}
            if wrong: bad.append((n, wrong))
        said = [(n, w) for n, w in bad]; only_config = all(n == "config.toml" and set(w) == {"config"} for n, w in bad)
        row("damaged files", how, not bad or only_config, f"{len(names) - len(bad)}/{len(names)} fine; {said}")
    f = base / "all"; shutil.copytree(good, f)
    for p in (f / "triple").rglob("*"):
        if p.is_file(): p.write_bytes(b"{{{ \xff\xfe not this")
    def window():
        p = subprocess.Popen([PY, "-I", "-m", "triple", "app"], env={**env, "APPDATA": str(f)}, stderr=subprocess.PIPE); ok = until(lambda: any(t == "Triple" for t in titles()), 40, .2); time.sleep(4); alive = p.poll() is None; end(p); return bool(ok) and alive, p.stderr.read().decode("utf-8", "replace")[-300:]
    guarded("damaged files", "모든 파일이 깨졌을 때 창이 열림", window)
    def tools():
        r = subprocess.run([PY, "-I", "-c", "import sys;from pathlib import Path;from triple.claude_session import write_mcp_config, try_tools;print('N', try_tools(write_mcp_config(Path(sys.argv[1]), live=True, speak=False), 60))", str(base / "mcp.json")], env={**env, "APPDATA": str(f)}, capture_output=True, timeout=120); return b"N 7" in r.stdout or b"N 6" in r.stdout, (r.stdout + r.stderr[-300:]).decode("utf-8", "replace")
    guarded("damaged files", "모든 파일이 깨졌을 때 도구가 켜짐", tools)
    def readonly():
        g = base / "ro"; shutil.copytree(good, g)
        for p in (g / "triple").rglob("*"):
            if p.is_file(): os.chmod(p, 0o444)
        got = load(g); return all("Traceback" not in v for v in got.values()), got
    guarded("damaged files", "읽기 전용 파일", readonly)
    def locked():
        import msvcrt
        g = base / "lk"; shutil.copytree(good, g); fs = [open(p, "r+b") for p in (g / "triple").glob("*.json")]; [msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1) for h in fs if os.fstat(h.fileno()).st_size]
        t = time.time(); got = load(g); [h.close() for h in fs]; took = time.time() - t; after = load(g); return took < 60 and "start" not in got and all(v == "ok" for v in after.values()), f"{took:.0f} s {got} afterwards {after}"
    guarded("damaged files", "다른 프로그램이 잡고 있는 파일(백신·백업)", locked)

NASTY = {"string": ["", " ", "가" * 5000, "\0", "../../..", "C:\\Windows\\System32", "a\nb\tc", "%s%n{}", "'; DROP TABLE x;--", "🧑‍🚀" * 50, "CON", "0"], "integer": [0, -1, 10**12, 3], "number": [0, -1e9, 1e308, 0.1, 5000], "boolean": [True, False], "array": [[], [{}], [{"action": "nope"}], [1, "x", None], [{"action": "press_element"}], [{"from": "", "to": ""}], [[None]]], "object": [{}, {"a": None}, {"x": [1]}]}
async def fuzz():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    rng = random.Random(281); seen = collections.Counter(); raw, slow, gone = [], [], 0; subprocess.Popen(["notepad.exe"]); await asyncio.sleep(2)
    for live, rounds in ((False, 12), (True, 6)):
        skip = {"listen", "triple_run_task", "schedule_task", "wait_learning"} | ({"open_app", "start_learning"} if live else set())
        params = StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--no-overlay"] + (["--live"] if live else []), env=dict(os.environ))
        async with stdio_client(params, errlog=open(f"fuzz-{live}.log", "w", encoding="utf-8")) as (r, w), ClientSession(r, w) as s:
            await s.initialize(); all_tools = (await s.list_tools()).tools; print("tools", len(all_tools))
            for t in all_tools:
                if t.name in skip: continue
                schema = getattr(t, "inputSchema", None) or t.input_schema; props = schema.get("properties", {}); need = schema.get("required", [])
                for i in range(rounds):
                    given = {}
                    for k, p in props.items():
                        if k not in need and rng.random() < .4: continue
                        kind = p.get("type") or next((a.get("type") for a in p.get("anyOf", []) if a.get("type") != "null"), "string"); pool = NASTY.get(kind, NASTY["string"])
                        given[k] = rng.choice(pool if rng.random() < .85 else NASTY[rng.choice(list(NASTY))])
                        if "sec" in k or "timeout" in k: given[k] = rng.choice([0, -1, 1, 0.1, "x", None])
                    if t.name == "show_step": given["wait_s"] = rng.choice([0, -1, 1, 0.1, 2])  # it waits for the user, as listen does
                    a = time.perf_counter()
                    try: res = await asyncio.wait_for(s.call_tool(t.name, given), 45); text = " ".join(getattr(c, "text", "") for c in res.content)
                    except asyncio.TimeoutError: slow.append((live, t.name, given, 45)); seen["timeout"] += 1; continue
                    except Exception as exc: text = f"raised {type(exc).__name__}: {exc}"; seen["raised"] += 1; gone += "losed" in text
                    took = time.perf_counter() - a; seen["calls"] += 1
                    if took > 12: slow.append((live, t.name, str(given)[:120], round(took, 1)))
                    if re.search(r"\b(TypeError|KeyError|AttributeError|IndexError|ZeroDivisionError|UnicodeEncodeError|OverflowError|RecursionError|AssertionError|NameError|not subscriptable|has no attribute|object is not|unsupported operand|Traceback|codec can't|embedded null|list index|expected str)\b", text) and "validation error" not in text: raw.append((live, t.name, str(given)[:140], text[:200])); seen["raw python error"] += 1
            try: alive = "Error" not in str(await asyncio.wait_for(s.call_tool("list_files", {"folder": "문서"}), 20))[:40]
            except Exception: alive = False
            row("nonsense to every tool", f"서버가 살아 있음 (live={live})", alive, dict(seen))
    for x in raw: print("RAW", x)
    for x in slow: print("SLOW", x)
    row("nonsense to every tool", "파이썬 내부 오류가 그대로 새지 않음", not raw, f"{len(raw)} of {seen['calls']}: {sorted({x[1] for x in raw})}"); row("nonsense to every tool", "45초 넘게 멈추지 않음", not seen["timeout"], slow[:4])

async def two_servers():
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    p = StdioServerParameters(command=PY, args=["-I", "-m", "triple", "mcp", "--live"], env=dict(os.environ)); (DOCS / "같이.csv").write_text("a,b\n", encoding="utf-8"); finger = Finger(); finger.start()
    async with stdio_client(p) as (r, w), ClientSession(r, w) as a, stdio_client(p) as (r2, w2), ClientSession(r2, w2) as b:
        await a.initialize(); await b.initialize(); said = []
        async def rows(s, who, at):
            for i in range(6): got = await s.call_tool("write_sheet", {"file": "문서/같이.csv", "start": f"A{at + i}", "rows": [[who, i]]}); said.append(" ".join(getattr(c, "text", "") for c in got.content)[:90])
        await asyncio.gather(rows(a, "하나", 2), rows(b, "둘", 8)); text = (DOCS / "같이.csv").read_text(encoding="utf-8-sig"); lost = [f"{who},{i}" for who in ("하나", "둘") for i in range(6) if f"{who},{i}" not in text]
        row("two at once", "두 트리플이 같은 파일에 쓰기: 잃은 줄 없음", not lost, f"lost {lost} cards {finger.cards} {said[:3]}")
        for n in range(5): (DOWN / f"둘이 {n}.txt").write_text(str(n), encoding="utf-8")
        async def move(s): return " ".join(getattr(c, "text", "") for c in (await s.call_tool("move_files", {"moves": [{"from": f"다운로드/둘이 {n}.txt", "to": "문서"} for n in range(5)]})).content)[:120]
        got = await asyncio.gather(move(a), move(b)); there = sum((DOCS / f"둘이 {n}.txt").exists() for n in range(5)); row("two at once", "두 트리플이 같은 파일을 옮기기: 잃은 파일 없음", there == 5, f"{there}/5 {got}")

def clash():
    def twice():
        ps = [subprocess.Popen([PY, "-I", "-m", "triple", "app"]) for _ in range(4)]; time.sleep(20); n = titles().count("Triple"); alive = [p.poll() is None for p in ps]; [end(p) for p in ps]; return n == 1 and sum(alive) == 1, f"windows {n} running {alive}"
    guarded("two at once", "앱을 동시에 네 번 켜면 창 하나", twice)
    try: asyncio.run(two_servers())
    except BaseException as exc: row("two at once", "두 서버", False, f"{type(exc).__name__} {exc}")
    def orphans():
        before = {p.pid for p in triples()}; p = subprocess.Popen([PY, "-I", "-m", "triple", "app"]); time.sleep(15); fam = [q.pid for q in family(p.pid)]; p.kill(); time.sleep(15); left = [q for q in fam if psutil.pid_exists(q) and q != p.pid]; names = [psutil.Process(q).name() for q in left if psutil.pid_exists(q)]; [psutil.Process(q).kill() for q in left if psutil.pid_exists(q)]; return not left, f"of {len(fam)} left {names}"
    guarded("ended", "앱이 강제로 꺼져도 남는 프로그램 없음", orphans)
    def stdin():
        p = subprocess.Popen([PY, "-I", "-m", "triple", "mcp", "--live"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(8); p.stdin.close(); t = time.time()
        try: p.wait(20); return True, f"{time.time() - t:.1f} s"
        except subprocess.TimeoutExpired: p.kill(); return False, "still there after 20 s"
    guarded("ended", "클로드가 꺼지면 도구 서버도 꺼짐", stdin)
    def drive(code, seconds=60):
        head = "import sys,time,subprocess,threading,ctypes,os\nsys.path.insert(0,r'%s')\nsys.stdout.reconfigure(encoding='utf-8')\nfrom eval_common import *\nfrom triple.config import Config\nfrom triple.direct import DirectTools, build_default_runtime\ntools=DirectTools(Config(live=True,overlay=False),build_default_runtime)\ntools.rt.overlay.confirm=lambda *a,**k:False\n" % HERE
        return subprocess.Popen([PY, "-I", "-c", head + code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    def out(p, seconds=60):
        try: return p.communicate(timeout=seconds)[0].decode("utf-8", "replace")
        except subprocess.TimeoutExpired: p.kill(); return "HANG " + p.communicate()[0].decode("utf-8", "replace")
    down = lambda: [k for k in (0x10, 0x11, 0x12, 0x5B) if ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000]
    def killed():
        subprocess.Popen(["notepad.exe"]); time.sleep(3); p = drive("print('go',flush=True)\nwhile True: tools.press_key('ctrl+shift+End'); tools.press_key('ctrl+a')\n"); p.stdout.readline(); time.sleep(2.3); p.kill(); time.sleep(.5); held = down(); [ctypes.windll.user32.keybd_event(k, 0, 2, 0) for k in held]; return not held, f"still held: {held}"
    for i in range(3): guarded("ended", f"일하다 강제로 꺼져도 눌린 키가 안 남음 ({i + 1})", killed)
    url = serve()
    def browser_dies():
        c = chrome(url + "/", "die"); until(lambda: "신청서" in title(), 15); time.sleep(3); p = drive("print('go',flush=True)\nt=time.perf_counter()\nprint('SAID',tools.do_steps([{'action':'type_into','field':'이름','text':'a'},{'action':'wait','seconds':3},{'action':'press_element','text':'저장'},{'action':'read_page'}])[-300:].replace(chr(10),' '),round(time.perf_counter()-t,1))\n"); p.stdout.readline(); time.sleep(2.5); subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], capture_output=True); s = out(p); return "HANG" not in s and "SAID" in s and "Traceback" not in s, s[-300:]
    guarded("in the middle", "일하는 중에 브라우저가 꺼짐", browser_dies)
    def resolution():
        class DM(ctypes.Structure): _fields_ = [("name", ctypes.c_wchar * 32), ("a", ctypes.c_ushort * 2), ("size", ctypes.c_ushort), ("extra", ctypes.c_ushort), ("fields", ctypes.c_ulong), ("pos", ctypes.c_long * 2), ("o", ctypes.c_ulong * 2), ("s", ctypes.c_short * 5), ("form", ctypes.c_wchar * 32), ("log", ctypes.c_ushort), ("bpp", ctypes.c_ulong), ("w", ctypes.c_ulong), ("h", ctypes.c_ulong), ("rest", ctypes.c_ulong * 10)]
        u = ctypes.windll.user32; was = u.GetSystemMetrics(0), u.GetSystemMetrics(1); chrome(url + "/", "res"); until(lambda: "신청서" in title(), 15); time.sleep(3); CAME.clear()
        p = drive("import re\ntools.screenshot(); print('go',flush=True); sys.stdin.readline() if 0 else time.sleep(6)\ntools.screenshot()\nm=re.search(r'\\((\\d+), (\\d+)\\)',tools.find_element('저장')); print('SAID',tools.click(int(m[1]),int(m[2])),m[0]);print(tools.press_element('약관 동의'))\n"); p.stdout.readline(); d = DM(); d.size = ctypes.sizeof(DM); d.fields = 0x180000; d.w, d.h = (1280, 1024) if was != (1280, 1024) else (1024, 768); r = u.ChangeDisplaySettingsW(ctypes.byref(d), 0); now = u.GetSystemMetrics(0), u.GetSystemMetrics(1); s = out(p); got = [k for k, _ in CAME]; u.ChangeDisplaySettingsW(None, 0)
        if now == was: return False, f"NOT DONE: the runner did not change its resolution ({r})"
        return "saved" in got and "agree" in got, f"{was} -> {now}: {got} {s[-250:]}"
    guarded("in the middle", "일하는 중에 해상도가 바뀜", resolution)
    def explorer():
        p = subprocess.Popen([PY, "-I", "-m", "triple", "app", "--hidden"]); time.sleep(12); subprocess.run(["taskkill", "/f", "/im", "explorer.exe"], capture_output=True); time.sleep(3); subprocess.Popen(["explorer.exe"]); time.sleep(8); alive = p.poll() is None; r = subprocess.run([PY, "-I", "-m", "triple", "app"], timeout=40); ok = until(lambda: "Triple" in titles(), 10); end(p); return alive and bool(ok), f"alive {alive} opens again {bool(ok)}"
    guarded("in the middle", "윈도우 탐색기가 다시 켜져도 앱이 살아 있고 다시 열림", explorer)
    def full():
        g = Path(tempfile.mkdtemp()); (DOWN / "큰.bin").write_bytes(b"1"); f = open(DOWN / "큰.bin", "rb"); p = drive("print(tools.move_files([{'from':'다운로드/큰.bin','to':'문서'},{'from':'다운로드/없는것.txt','to':'문서'}]))\n"); s = out(p); f.close(); return (DOWN / "큰.bin").exists() and "Traceback" not in s, s[-250:]
    guarded("in the middle", "쓰는 중인 파일 옮기기는 말로 알려줌", full)
    def twin():
        chrome(url + "/", "res"); time.sleep(1); return True
    names = HEAD % "메뉴" + "<ul>" + "".join(f"<li><a href=# onclick=\"did('menu','{n}');return false\">{n}</a></li>" for n in ("회사 소개", "제품", "고객 지원", "채용")) + "</ul><table><tr><td><a href=# onclick=\"did('menu','표 안');return false\">표 안 링크</a></td></tr></table><button onclick=\"did('menu','안쪽')\"><span>안쪽 글자</span></button><h3><a href=# onclick=\"did('menu','제목');return false\">제목 링크</a></h3><label><input type=radio onchange=\"did('menu','라디오')\">카드</label>"
    PAGES["/menu"] = names
    def menu():
        subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], capture_output=True); chrome(url + "/menu", "menu"); until(lambda: "메뉴" in title(), 15); time.sleep(4); CAME.clear(); s = out(drive("for n in ('회사 소개','고객 지원','표 안 링크','안쪽 글자','제목 링크','카드'): print(n,'->',tools.press_element(n)[:150].replace(chr(10),' '))\n")); got = [v for k, v in CAME if k == "menu"]; return len(got) == 6, f"{got} {s}"
    guarded("everyday pages", "목록(li) 속 링크, 표 속 링크, 제목 속 링크 누르기", menu)

FAKE = r'''import sys, json, time, os
how = os.environ.get("FAKE", "ok"); a = sys.argv[1:]
if "--version" in a: print("2.1.0 (Claude Code)"); sys.exit()
if "auth" in a or "status" in a: print(json.dumps({"loggedIn": how != "nologin", "authMethod": "claude.ai"})); sys.exit(0 if how != "nologin" else 1)
sys.stdout.reconfigure(encoding="utf-8"); say = lambda o: (sys.stdout.write((o if isinstance(o, str) else json.dumps(o, ensure_ascii=False)) + "\n"), sys.stdout.flush())
if how == "dies": sys.stderr.write("fatal: something\n"); sys.exit(1)
init = {"type": "system", "subtype": "init", "session_id": "s1", "mcp_servers": [{"name": "triple", "status": "failed" if how == "notools" else "connected"}], "tools": ["mcp__triple__screenshot"]}
def text(t): say({"type": "stream_event", "session_id": "s1", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}})
def result(t="다 했어요.", **k): say({"type": "result", "subtype": "success", "session_id": "s1", "is_error": False, "result": t, **k})
for line in sys.stdin:
    if '"user"' not in line: 
        try: m = json.loads(line)
        except ValueError: continue
        if m.get("type") == "control_request": say({"type": "control_response", "response": {"subtype": "success", "request_id": m.get("request_id")}}); 
        continue
    if how == "hang": time.sleep(9999)
    say(init)
    if how == "garbage": say("이건 json이 아님 {{{"); say("[]"); say("null"); say('{"type": 5}'); say({"type": "assistant", "message": None}); text("그래도 답"); result()
    elif how == "huge": text("가" * 3_000_000); result()
    elif how == "bytes": sys.stdout.buffer.write(b"\xff\xfe\x80 broken\n"); sys.stdout.flush(); text("살았다"); result()
    elif how == "limit": say({"type": "result", "subtype": "success", "session_id": "s1", "is_error": True, "result": "You've hit your limit · resets 3pm (Asia/Seoul)"})
    elif how == "offline": say({"type": "result", "subtype": "success", "session_id": "s1", "is_error": True, "result": "API Error: Connection error. getaddrinfo ENOTFOUND api.anthropic.com"})
    elif how == "overloaded": say({"type": "result", "subtype": "success", "session_id": "s1", "is_error": True, "result": "API Error: 529 {\"type\":\"error\",\"error\":{\"type\":\"overloaded_error\",\"message\":\"Overloaded\"}}"})
    elif how == "login": say({"type": "result", "subtype": "success", "session_id": "s1", "is_error": True, "result": "Invalid API key · Please run /login"})
    elif how == "halfway": text("하다가"); sys.exit(3)
    elif how == "silent": time.sleep(9999)
    elif how == "empty": result("")
    else: text("안녕하세요."); result()
'''
def claude():
    box = Path(tempfile.mkdtemp()); (box / "fake.py").write_text(FAKE, encoding="utf-8"); (box / "claude.cmd").write_text(f'@"{sys.executable}" "{box / "fake.py"}" %*\r\n', encoding="ascii")
    want = {"ok": "안녕하세요", "garbage": "그래도 답", "huge": "가가가", "bytes": "살았다", "dies": "", "halfway": "", "limit": "한도", "offline": "인터넷", "overloaded": "", "login": "로그인", "notools": "", "empty": "", "hang": "", "silent": ""}
    for how, words in want.items():
        env = {**os.environ, "PATH": f"{box};{os.environ['PATH']}", "FAKE": how, "APPDATA": tempfile.mkdtemp()}
        try: r = subprocess.run([PY, "-I", str(HERE / "eval_errors_app.py"), how], env=env, capture_output=True, timeout=150); s = r.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired as exc: s = "HANG " + (exc.stdout or b"").decode("utf-8", "replace"); subprocess.run(["taskkill", "/f", "/im", "msedgewebview2.exe"], capture_output=True)
        got = re.search(r"GOT (.*)", s); g = json.loads(got[1]) if got else {}; ok = bool(g) and (words in g["said"]) and (g["over"] or g["stopped"]) and g["again"] and len(g["said"].strip()) > 0
        row("Claude goes wrong", how, ok, {**g, "said": g.get("said", "")[-170:]} if g else s[-300:] + r.stderr.decode("utf-8", "replace")[-300:])

try: asyncio.run(fuzz()) if WHAT == "fuzz" else globals()[WHAT]()
except BaseException: traceback.print_exc()
for k in dict.fromkeys(r[0] for r in ROWS): print(f"ERRSUM|{WHAT}|{k}|{sum(ok for a, ok in ROWS if a == k)}/{sum(a == k for a, _ in ROWS)}")
sys.stdout.flush(); os._exit(0)
