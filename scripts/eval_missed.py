"""A button that is on the page and is not found for a moment: a fresh browser each time, the steps of scripts/chrome_check.py. python eval_missed.py <edge|chrome> <seconds> [busy]"""
import ctypes, http.server, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding="utf-8")
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chrome_check as C
u = ctypes.windll.user32
def front():
    h = u.GetForegroundWindow(); b, c = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
    u.GetWindowTextW(h, b, 200); u.GetClassNameW(h, c, 200); return f"{h}:{c.value}:{b.value[:30]}"
which, limit, busy = sys.argv[1], float(sys.argv[2]), "busy" in sys.argv
roots = (r"C:\Program Files", r"C:\Program Files (x86)")
tail = r"Microsoft\Edge\Application\msedge.exe" if which == "edge" else r"Google\Chrome\Application\chrome.exe"
exe = next(str(Path(r, tail)) for r in roots if Path(r, tail).exists())
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), C.Site); threading.Thread(target=srv.serve_forever, daemon=True).start()
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime); tools.rt.overlay.confirm = lambda *a, **k: True
burn = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count() or 4)] if busy else []
began, n, missed = time.time(), 0, []
while time.time() - began < limit:
    n += 1; C.CAME.clear(); tools.rt.guard.reset(); tools._typed_there = ()
    p = subprocess.Popen([exe, "--no-first-run", "--no-default-browser-check", "--lang=ko", "--user-data-dir=" + tempfile.mkdtemp(), f"http://127.0.0.1:{srv.server_port}/"])
    if not C.until(lambda: "크롬 점검" in C.title(), 25) or not C.until(lambda: tools.uia.elements_named("찾아보기"), 15):
        print(f"MISSED|{n}|the page never came|{front()}", flush=True)
    else:
        tools.list_elements(); before = front()
        typed = tools.type_into("검색어", "아이유 노래"); t0 = time.time(); trail, last, gone = [], None, 0
        said = None
        while time.time() - t0 < 1.5:  # every moment afterwards: is it there?
            got = tools.uia.elements_named("찾아보기"); now = (len(got or []), len(tools.uia.elements_named("") or []) if not got else -1, front())
            if now != last: trail.append(f"{1000 * (time.time() - t0):.0f} ms {now}"); last = now
            gone += not got; time.sleep(0.005)
        if gone or not typed.startswith("typed"):
            missed.append(n); print(f"MISSED|{n}|{typed}|before {before}|" + " ; ".join(trail[:12]), flush=True)
        if len(trail) and n == 1: print("FIRST|", trail, flush=True)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True); time.sleep(0.2)
print(f"HELD|missed|{which}{' busy' if busy else ''}|{'FAIL' if missed else 'PASS'}|{len(missed)} of {n}: {missed}", flush=True)
[b.kill() for b in burn]; os._exit(0)
