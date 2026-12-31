"""Triple's window when the web view does not come at the first try: its browser is ended while it starts. python eval_start.py <folder of the code> <times>"""
import os, subprocess, sys, time
from pathlib import Path
CODE = str(Path(sys.argv[1]).resolve())
ONE = r'''
import os, sys, tempfile, threading, time
sys.path.insert(0, sys.argv[1]); os.environ["APPDATA"] = tempfile.mkdtemp()
import psutil
from triple import app as app_module, app_window
class P:
    session_id = "p"
    def send(self, *a, **k): yield from ()
    def use_model(self, m): ...
    def interrupt(self): ...
    close = interrupt
app_module.App._claude = lambda self, resume: P()
kills = int(sys.argv[2]); killed = []
def killer():
    end, me = time.time() + 30, psutil.Process()
    while len(killed) < kills and time.time() < end:
        for c in me.children():
            try:
                if "msedgewebview2" in c.name().lower() and c.pid not in killed: c.kill(); killed.append(c.pid); break
            except psutil.Error: pass
        time.sleep(0.002)
threading.Thread(target=killer, daemon=True).start()
T = time.time()
def drive(page, app, window, leave):
    end = time.time() + 40; ok = False
    while time.time() < end and not ok:
        ok = page.events.loaded.is_set() and page.native.browser.webview is not None
        time.sleep(0.05)
    said = ""
    if ok:
        try: said = page.evaluate_js("document.querySelector('#mode') && document.querySelector('#mode').value")
        except Exception as exc: said = repr(exc)
    print("GOT", ok and bool(said), said, f"{time.time() - T:.1f} s", "killed", len(killed), flush=True); os._exit(0)
threading.Timer(60, lambda: os._exit(3)).start()
app_window.run(on_ready=drive)
'''
for kills in (0, 1, 2):
    good, seen = 0, []
    for i in range(int(sys.argv[2])):
        r = subprocess.run([sys.executable, "-c", ONE, CODE, str(kills)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        got = next((x for x in r.stdout.splitlines() if x.startswith("GOT")), f"exit {r.returncode}")
        good += got.startswith("GOT True"); seen.append(got + (" | " + next((x.strip() for x in r.stderr.splitlines() if "HRESULT" in x or "0x8" in x), "")[:120]))
    print(f"HELD|start|browser ended {kills} times|{'PASS' if good == len(seen) else 'FAIL'}|{good} of {len(seen)}: {seen}", flush=True)
