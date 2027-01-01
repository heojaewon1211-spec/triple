"""What the tests of the released Triple 2.10.0 share: a page that tells what really arrived, and what a program uses."""
import ctypes, http.server, json, os, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

PY = os.environ.get("TRIPLE_PYTHON") or r"C:\Program Files\Triple\python\python.exe"
CAME = []
HEAD = """<!doctype html><meta charset=utf-8><title>%s</title><style>body{font:20px sans-serif;margin:30px}input,button,textarea,select{font:inherit;margin:6px;padding:6px}</style>
<script>const did=(k,v='1')=>fetch('/did?'+new URLSearchParams({k,v}));window.tell=did</script>"""
SOAK = HEAD % "신청서" + """<h1>신청서</h1><p><label>이름 <input id=n oninput="did('name',value)"></label> <label>메모 <textarea oninput="did('memo',value)"></textarea></label></p>
<p><button onclick="did('saved',n.value)">저장</button> <button onclick="did('sent')">보내기</button> <label><input type=checkbox onchange="did('agree',checked)">약관 동의</label></p>
<div id=l></div><script>for(let i=1;i<=200;i++)l.insertAdjacentHTML('beforeend','<p><a href=# onclick="did(\\'item\\','+i+');return false">소식 '+i+'번</a></p>')</script>"""
PAGES = {"/": SOAK}

class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        at = urlsplit(self.path)
        if at.path == "/did":
            q = dict(parse_qsl(at.query, keep_blank_values=True)); CAME.append((q.get("k"), q.get("v"))); body = b"ok"
        else:
            page = PAGES.get(at.path)
            if page is None: self.send_response(404); self.end_headers(); return
            body = page.encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): ...

def serve():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site); threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"

def chrome(url, profile="eval"):
    exe = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    return subprocess.Popen([str(exe), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={os.environ['TEMP']}\\{profile}", "--window-size=1200,900", "--window-position=10,10", url])

def until(ask, seconds=5.0, every=0.05):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        got = ask()
        if got: return got
        time.sleep(every)
    return ask()

def title():
    u = ctypes.windll.user32; b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(u.GetForegroundWindow(), b, 300); return b.value

def titles():
    u, out = ctypes.windll.user32, []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        if u.IsWindowVisible(ctypes.c_void_p(h)):
            b = ctypes.create_unicode_buffer(300); u.GetWindowTextW(ctypes.c_void_p(h), b, 300)
            if b.value: out.append(b.value)
        return True
    u.EnumWindows(each, 0); return out

def uses(pid):
    """Memory, handles, threads, GDI and USER objects and processor seconds of a program and all it started."""
    import psutil
    k, u = ctypes.windll.kernel32, ctypes.windll.user32
    k.OpenProcess.restype = ctypes.c_void_p
    rows = dict(n=0, rss=0, private=0, handles=0, threads=0, gdi=0, user=0, cpu=0.0)
    try: family = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]
    except psutil.Error: return rows
    for p in family:
        try:
            m = p.memory_info(); t = p.cpu_times()
            h = k.OpenProcess(0x400, 0, p.pid)
            rows["gdi"] += u.GetGuiResources(ctypes.c_void_p(h), 0); rows["user"] += u.GetGuiResources(ctypes.c_void_p(h), 1); k.CloseHandle(ctypes.c_void_p(h))
            rows["n"] += 1; rows["rss"] += m.rss / 2**20; rows["private"] += m.private / 2**20
            rows["handles"] += p.num_handles(); rows["threads"] += p.num_threads(); rows["cpu"] += t.user + t.system
        except psutil.Error: pass
    return {k: round(v, 1) for k, v in rows.items()}

class Finger(threading.Thread):
    """A user who presses 지금 실행 on Triple's card with the mouse, when `yes`; else leaves it alone."""
    def __init__(self): super().__init__(daemon=True); self.yes, self.cards, self.seen = True, 0, 0
    def run(self):
        from ctypes import wintypes as w
        u = ctypes.windll.user32
        while True:
            time.sleep(0.25); cards = []
            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def each(h, _):
                if u.IsWindowVisible(ctypes.c_void_p(h)):
                    c = ctypes.create_unicode_buffer(60); u.GetClassNameW(ctypes.c_void_p(h), c, 60); r = w.RECT(); u.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
                    if c.value == "TkTopLevel" and 440 <= r.right - r.left <= 480 and r.bottom - r.top > 110: cards.append(r)
                return True
            u.EnumWindows(each, 0)
            if cards:
                self.seen += 1
                if self.yes:
                    r = cards[0]; time.sleep(0.3); u.SetCursorPos(r.right - 60, r.bottom - 32); time.sleep(0.05); u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); self.cards += 1; time.sleep(0.6)

def slope(points):
    """Growth an hour, by least squares over the last three quarters (the first is for warming up)."""
    p = points[len(points) // 4:]
    if len(p) < 3: return 0.0
    mx, my = sum(x for x, _ in p) / len(p), sum(y for _, y in p) / len(p)
    d = sum((x - mx) ** 2 for x, _ in p)
    return 3600 * sum((x - mx) * (y - my) for x, y in p) / d if d else 0.0

def told(rows, name):
    print(f"\n== {name}: {len(rows)} samples over {rows[-1]['t'] / 3600:.2f} h")
    for k in ("n", "rss", "private", "handles", "threads", "gdi", "user"):
        v = [r[k] for r in rows]; print(f"USE {name} {k}: first {v[0]} after 10 min {v[min(10, len(v) - 1)]} last {v[-1]} most {max(v)} growth an hour {slope([(r['t'], r[k]) for r in rows]):+.2f}")
    a, b = rows[min(10, len(rows) - 1)], rows[-1]
    if b["t"] > a["t"]: print(f"USE {name} cpu: {100 * (b['cpu'] - a['cpu']) / (b['t'] - a['t']):.2f} % of one processor", flush=True)
