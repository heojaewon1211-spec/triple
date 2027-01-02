"""The files of the release, as a user gets them: put in anew, asked for its version, looked over. python eval_released.py <msi> <version>"""
import json, os, subprocess, sys, time
from pathlib import Path
msi, want = Path(sys.argv[1]).resolve(), sys.argv[2]; bad = 0
def row(name, ok, more=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", name, more, flush=True)
t = time.time(); r = subprocess.run(["msiexec", "/i", str(msi), "/qn"]); row("put in", r.returncode == 0, f"{time.time() - t:.0f} s")
home = Path(r"C:\Program Files\Triple"); py = str(home / "python" / "python.exe")
def run(*a, **k): return subprocess.run([py, "-I", "-X", "utf8", *a], capture_output=True, text=True, encoding="utf-8", timeout=120, **k)
row("its version", want in run("-m", "triple", "--version").stdout, run("-m", "triple", "--version").stdout.strip())
d = run("-m", "triple", "doctor", "--json"); print(d.stdout[-1500:]); row("the doctor answers", d.stdout.strip().startswith(("{", "[")))
new = run("-c", "import triple.pictures, triple.guiding, triple.pace; print('there')"); row("the new parts are in it", "there" in new.stdout, new.stderr[-300:])
app = subprocess.Popen([py.replace("python.exe", "pythonw.exe"), "-I", "-m", "triple", "app"]); import ctypes
def up():
    u, out = ctypes.windll.user32, []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(h, _):
        b = ctypes.create_unicode_buffer(200); u.GetWindowTextW(ctypes.c_void_p(h), b, 200)
        if u.IsWindowVisible(ctypes.c_void_p(h)) and b.value == "Triple": out.append(h)
        return True
    u.EnumWindows(each, 0); return out
t = time.time()
while time.time() - t < 60 and not up(): time.sleep(0.2)
row("its window comes up", bool(up()), f"{time.time() - t:.1f} s"); time.sleep(5); row("and stays", app.poll() is None and bool(up()))
sys.exit(bool(bad))
