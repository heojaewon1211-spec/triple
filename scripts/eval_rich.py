"""Text into a rich text field of a page in the real Chrome, many times: what Triple says against what the page has. python eval_rich.py <folder of the code> <times>"""
import ctypes, http.server, sys, threading, time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
CODE = str(Path(sys.argv[1]).resolve()); N = int(sys.argv[2]); sys.path.insert(0, CODE); sys.stdout.reconfigure(encoding="utf-8")
NOW, DID, CLEAR = [None], [], [False]
PAGE = """<!doctype html><meta charset=utf-8><title>글칸</title><div id=b contenteditable role=textbox aria-label="본문" oninput="fetch('/did?'+new URLSearchParams({t:this.innerText}))" style="border:1px solid;min-height:60px;margin:40px"></div>
<script>setInterval(async()=>{const r=await fetch('/now?'+new URLSearchParams({t:b.innerText,f:document.activeElement===b}));if(await r.text()==='clear'){b.innerHTML='';b.blur()}},80)</script>"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        at = urlparse(self.path); q = parse_qs(at.query, keep_blank_values=True); body = b"ok"
        if at.path == "/now":
            NOW[0] = q["t"][0]
            if CLEAR[0]: body = b"clear"; CLEAR[0] = False
        elif at.path == "/did": DID.append(q["t"][0])
        else: body = PAGE.encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime); tools.rt.overlay.confirm = lambda *a, **k: False
import subprocess, tempfile
exe = next(p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if Path(p).exists())
subprocess.Popen([exe, "--no-first-run", "--no-default-browser-check", "--user-data-dir=" + tempfile.mkdtemp(), "--start-maximized", f"http://127.0.0.1:{srv.server_port}/"])
def title():
    b = ctypes.create_unicode_buffer(200); ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), b, 200); return b.value
def until(ask, s):
    end = time.time() + s
    while time.time() < end:
        if ask(): return True
        time.sleep(.02)
    return False
print("page", until(lambda: NOW[0] is not None, 40), flush=True); until(lambda: "글칸" in title(), 10); time.sleep(3)
if NOW[0] is None: sys.exit("no page")
clean = lambda t: " ".join((t or "").replace("\xa0", " ").split())
TEXT, lied, told, late = "안녕하세요 반가워요", [], [], 0
T0 = time.time(); done = 0
for i in range(N):
    if time.time() - T0 > 240: break
    done += 1
    CLEAR[0] = True; until(lambda: not CLEAR[0], 3); until(lambda: clean(NOW[0]) == "", 3); time.sleep(.1); tools._typed_there = (); DID.clear(); tools.rt.guard.reset()
    t = time.time(); said = tools.type_into("본문", TEXT); took = time.time() - t
    ok = until(lambda: clean(NOW[0]) == TEXT, 2)
    if ok and not any(clean(d) == TEXT for d in DID): time.sleep(.5); late += not any(clean(d) == TEXT for d in DID)
    if not ok: (lied if said.startswith("typed") else told).append((i, said[:80], NOW[0], DID[-3:], round(took, 2)))
    if not ok or i % 25 == 0: print(f"STEP|{i}|{time.time() - T0:.0f} s|took {took:.2f}|{ok}|{said[:90]}|now {NOW[0]!r}|{DID[-2:]}|{title()}", flush=True)
print(f"HELD|rich|{done} times, said typed and it was not|{'PASS' if not lied else 'FAIL'}|{len(lied)} {lied[:5]}; told as an error {len(told)} {told[:3]}; there but its event late {late}", flush=True)
