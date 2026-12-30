"""Ended by force while it presses keys: does one stay down? And a program that takes long to come up. python eval_held.py keys|open <folder of the code>"""
import ctypes, os, random, subprocess, sys, time
from pathlib import Path
WHAT, CODE = sys.argv[1], str(Path(sys.argv[2]).resolve())
sys.path.insert(0, CODE); sys.stdout.reconfigure(encoding="utf-8")
u = ctypes.windll.user32
KEYS = (0x01, 0x10, 0x11, 0x12, 0x5B, 0x23, 0x41)
down = lambda: [hex(k) for k in KEYS if u.GetAsyncKeyState(k) & 0x8000]
HEAD = f"import sys,time\nsys.path.insert(0,r'{CODE}')\nfrom triple.config import Config\nfrom triple.direct import DirectTools, build_default_runtime\ntools=DirectTools(Config(live=True,overlay=False),build_default_runtime)\ntools.rt.overlay.confirm=lambda *a,**k:False\n"
def child(code): return subprocess.Popen([sys.executable, "-c", HEAD + code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
def free():
    for k in KEYS[1:]: u.keybd_event(k, 0, 2, 0)
    u.mouse_event(4, 0, 0, 0, 0); time.sleep(.1)
def row(name, ok, said=""): print(f"HELD|{WHAT}|{name}|{'PASS' if ok else 'FAIL'}|{said}", flush=True)

if WHAT == "keys":
    subprocess.Popen(["notepad.exe"]); time.sleep(3); bad = []; N = 60
    for i in range(N):
        p = child("print('go',flush=True)\nwhile True: tools.press_key('ctrl+shift+End'); tools.press_key('ctrl+a'); tools.rt.executor.run('left_click',{'coordinate':[300,300],'text':'ctrl'})\n")
        first = p.stdout.readline(); time.sleep(random.uniform(.8, 1.6)); alive = p.poll() is None; p.kill(); p.wait(); time.sleep(.4)
        held = down()
        if held or not alive: bad.append((i, held, alive, first[:100] if not alive else ""))
        free()
    print(f"HELD|{WHAT}|killed {N} times in the middle of shortcuts|{'PASS' if not bad else 'FAIL'}|{len(bad)} with a key down: {bad}", flush=True)
    if (Path(CODE) / "triple" / "held.py").exists():
        for name, code, want in (("ctrl held", "tools.rt.executor.run('hold_key',{'text':'ctrl','duration':20})", "0x11"),
                                 ("drag with shift", "tools.rt.executor._while_down([__import__('pynput.keyboard',fromlist=['Key']).Key.ctrl],lambda:(tools.rt.executor.mouse.press(__import__('pynput.mouse',fromlist=['Button']).Button.left),time.sleep(20)),'left')", "0x1")):
            p = child(f"import triple.held as h; h._watched=lambda:None\nprint('go',flush=True)\n{code}\n"); p.stdout.readline(); time.sleep(1.5); p.kill(); p.wait(); time.sleep(.3); left = down()
            q = child("print('go',flush=True)\ntime.sleep(20)\n"); q.stdout.readline(); after = down(); q.kill(); free()
            row(f"{name}: the next Triple lets go", want in left and not after, f"after the kill {left}, after the next start {after}")
        # two at once: the one that lives keeps its key
        p = child("print('go',flush=True)\ntools.rt.executor.run('hold_key',{'text':'ctrl','duration':12})\n"); p.stdout.readline(); time.sleep(1)
        q = child("print('go',flush=True)\ntime.sleep(5)\n"); q.stdout.readline(); mid = down(); p.wait(); time.sleep(.3); row("a living one keeps its key", mid == ["0x11"] and not down(), f"{mid} then {down()}"); q.kill()
    p = child("e=tools.rt.executor\nr=[]\nfor i in range(100):\n t=time.perf_counter(); e.run('key',{'text':'ctrl+shift'}); r.append(time.perf_counter()-t)\nprint('median %.1f ms, slowest %.1f ms'%(sorted(r)[50]*1000,max(r)*1000),flush=True)\n"); row("a shortcut takes", True, [x for x in p.communicate(timeout=60)[0].decode('utf-8','replace').splitlines() if 'median' in x])
    import psutil
    left = [q.info for q in psutil.process_iter(["pid", "cmdline"]) if any("held.py" in str(a) and "eval_held" not in str(a) for a in q.info["cmdline"] or [])]; row("no small process is left", not left, left)
else:
    from triple import apps
    from triple.config import Config
    from triple.direct import DirectTools, build_default_runtime
    from triple.reflex import Reflex
    late = Path(os.environ["TEMP"]) / "late.py"
    late.write_text("import time,sys\ntime.sleep(float(sys.argv[1]))\nimport tkinter\nr=tkinter.Tk(); r.title('late one'); r.geometry('400x300'); r.after(9000,r.destroy); r.mainloop()\n")
    exe = Path(sys.base_prefix) / "notepad.exe"; exe.write_bytes((Path(sys.base_prefix) / "python.exe").read_bytes())
    t = time.time(); got = apps.open_and_wait("x", timeout=10.0, name="메모장", start=lambda _: subprocess.Popen([str(exe), str(late), "18"], creationflags=0x08000000))
    row("a window that comes after 18 s", got == "late one", f"{got!r} {time.time() - t:.1f} s"); time.sleep(10)
    t = time.time(); got = apps.open_and_wait("x", timeout=5.0, name="메모장", start=lambda _: subprocess.Popen([str(exe), "-c", "import time;time.sleep(1)"], creationflags=0x08000000))
    row("ends at once: not waited for longer", got == "" and time.time() - t < 7, f"{got!r} {time.time() - t:.1f} s")
    t = time.time(); got = apps.open_and_wait("x", timeout=3.0, name="메모장", start=lambda _: subprocess.Popen([str(exe), "-c", "import time;time.sleep(40)"], creationflags=0x08000000))
    row("never a window: the wait ends", got == "" and time.time() - t < 11, f"{got!r} {time.time() - t:.1f} s")
    tools = DirectTools(Config(live=True, overlay=False), build_default_runtime); tools.rt.overlay.confirm = lambda *a, **k: False
    import psutil, threading
    log, on = [], [True]
    def look():
        last = None; t0 = time.time()
        while on[0]:
            ps = []
            for q in psutil.process_iter(["name", "pid", "create_time", "cmdline"]):
                if q.info["name"] in ("chrome.exe", "setup.exe", "updater.exe") : ps.append((q.info["name"], q.info["pid"], round(q.info["create_time"] - t0, 1), next((a for a in q.info["cmdline"] or [] if a.startswith("--type")), " ".join((q.info["cmdline"] or ["?"])[1:])[:150])))
            ws = [w for w in all_windows() if "hrome" in w[1] or "Chrome" in w[2]]
            now = ([p for p in ps if "--type" not in p[3]], len(ps), ws)
            if now != last: log.append((round(time.time() - t0, 1), now)); last = now
            time.sleep(.15)
    def all_windows():
        out = []
        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(h, _):
            b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(ctypes.c_void_p(h), b, 200); c = ctypes.create_unicode_buffer(100); u.GetClassNameW(ctypes.c_void_p(h), c, 100)
            if u.IsWindowVisible(ctypes.c_void_p(h)): out.append((h, b.value, c.value))
            return True
        u.EnumWindows(each, 0); return out
    print("TARGET", tools.apps.find("크롬"), flush=True)
    for busy in (False, True):
        burn = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(2 * (os.cpu_count() or 2) if busy else 0)]
        for i in range(4):
            tools.rt.guard.reset(); log.clear(); on[0] = True; th = threading.Thread(target=look); th.start(); t = time.time(); said = Reflex(tools, (0, 0))("크롬 열어줘"); took = time.time() - t
            front = apps.visible_windows().get(apps.front_window(), ""); time.sleep(6 if "아직" in str(said) else 0); on[0] = False; th.join()
            how = ("killed", "closed")[i % 2]
            row(f"크롬 열어줘, busy {busy} ({i + 1})", "Chrome" in front and said == "크롬 열기", f"{took:.1f} s {said!r} front {front!r}; ends {how}")
            if "아직" in str(said):
                for l in log: print("LOG|", l, flush=True)
            if how == "closed":
                for h in apps.windows_called("크롬"): u.PostMessageW(ctypes.c_void_p(h), 0x10, 0, 0)
                time.sleep(4)
            else: subprocess.run(["taskkill", "/f", "/im", "chrome.exe"], capture_output=True); time.sleep(2)
        [p.kill() for p in burn]
