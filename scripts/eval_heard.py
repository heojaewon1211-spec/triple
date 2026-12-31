"""What the page of scripts/chrome_check.py tells of its fields, does it arrive? With the check's own server as it was (5 waiting) and with room. python eval_heard.py <seconds>"""
import ctypes, os, subprocess, sys, tempfile, threading, time, http.server
from pathlib import Path
from urllib.parse import parse_qs, urlparse
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding="utf-8")
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime
CAME, NOW = [], [None]
PAGE = """<!doctype html><meta charset=utf-8><title>글칸</title><div id=b contenteditable role=textbox aria-label="본문" oninput="fetch('/did?'+new URLSearchParams({t:this.innerText}))" style="border:1px solid;min-height:60px;margin:40px"></div>"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        at = urlparse(self.path); q = parse_qs(at.query, keep_blank_values=True); body = b"ok"
        if at.path == "/did": CAME.append((time.time(), q["t"][0]))
        elif at.path == "/": body = PAGE.encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
class Room(http.server.ThreadingHTTPServer): request_queue_size = 128
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime); tools.rt.overlay.confirm = lambda *a, **k: False
exe = next(p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if Path(p).exists())
def title():
    b = ctypes.create_unicode_buffer(200); ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), b, 200); return b.value
clean = lambda t: " ".join((t or "").replace("\xa0", " ").split())
TEXT = "안녕하세요 반가워요"
burn = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(2 * (os.cpu_count() or 4))]
for label, cls in (("5 waiting, as in the check", http.server.ThreadingHTTPServer), ("128 waiting", Room)):
    srv = cls(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    p = subprocess.Popen([exe, "--no-first-run", "--no-default-browser-check", "--user-data-dir=" + tempfile.mkdtemp(), "--start-maximized", f"http://127.0.0.1:{srv.server_port}/"])
    end = time.time() + 40
    while "글칸" not in title() and time.time() < end: time.sleep(.1)
    time.sleep(3); t0 = time.time(); n = lost = late = field = 0; waits = []
    while time.time() - t0 < float(sys.argv[1]):
        n += 1; CAME.clear(); tools._typed_there = ("본문", TEXT) if n > 1 else (); tools.rt.guard.reset()
        said = tools.type_into("본문", TEXT); done = time.time()
        el = next((e for e in tools._matches("본문") if e.kind in ("Edit", "Group", "Document")), None)
        there = clean(tools.uia.value_of(el)) if el else None; field += there == TEXT
        while time.time() - done < 6 and not any(clean(t) == TEXT for _, t in CAME): time.sleep(.01)
        at = next((w for w, t in CAME if clean(t) == TEXT), None)
        waits.append(9 if at is None else at - done); lost += at is None; late += at is not None and at - done > 2
        if at is None or at - done > 2: print(f"HEARD|{label}|{n}|{said[:60]}|the field has {there!r}|whole one after {waits[-1]:.2f} s|last {[t for _, t in CAME[-2:]]}", flush=True)
    print(f"HELD|heard|{label}|INFO|{n} times, the field had it {field}, told later than 2 s {late}, never {lost}; slowest {max(waits):.2f} s", flush=True)
    p.kill()
[b.kill() for b in burn]; os._exit(0)
