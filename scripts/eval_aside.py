"""Triple's own window goes aside and the text of the program behind it is read: many times, with what was in front.
python eval_aside.py <folder of the code> <seconds> [busy]"""
import ctypes, os, subprocess, sys, tempfile, threading, time
from pathlib import Path

CODE = str(Path(sys.argv[1]).resolve())
LIMIT, BUSY = float(sys.argv[2]), "busy" in sys.argv
sys.path.insert(0, CODE)
sys.stdout.reconfigure(encoding="utf-8")
os.environ["APPDATA"] = tempfile.mkdtemp()
from triple import app as app_module, app_window, uia as uia_module  # noqa: E402
from triple.claude_session import TextDelta, TurnEnd  # noqa: E402
from triple.direct import DirectTools  # noqa: E402

u = ctypes.windll.user32


def name(h):
    b, c = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
    u.GetWindowTextW(h, b, 200); u.GetClassNameW(h, c, 200)
    return f"{h}:{c.value}:{b.value[:40]}"


class Pretend:
    session_id = "pretend"
    def __init__(self): self.asked, self.words, self.pictures = 0, "", 0
    def send(self, text, images=None, **more):
        self.words, self.pictures = str(text), len(images or []); self.asked += 1
        yield TextDelta("네."); yield TurnEnd(True)
    def use_model(self, model): ...
    def interrupt(self): ...
    close = interrupt


SEEN = []
aside = app_window.Window.step_aside
def step_aside(self):
    t = time.perf_counter(); aside(self)
    SEEN.append(f"aside {1000 * (time.perf_counter() - t):.0f} ms -> {name(u.GetForegroundWindow())}")
app_window.Window.step_aside = step_aside
read = uia_module.WindowsUIA.text_in_front
def text_in_front(self, *a, **k):
    h = u.GetForegroundWindow()
    try:
        got = read(self, *a, **k)
    except Exception as exc:
        SEEN.append(f"read {name(h)} {type(exc).__name__}: {str(exc)[:80]}"); raise
    SEEN.append(f"read {name(h)} {type(got).__name__} {len(got)}"); return got
uia_module.WindowsUIA.text_in_front = text_in_front
ahead = DirectTools.text_ahead
def text_ahead(self):
    t = time.perf_counter()
    try:
        got = ahead(self)
    except Exception as exc:
        SEEN.append(f"ahead {type(exc).__name__}: {exc}"); raise
    SEEN.append(f"ahead {len(got)} letters {1000 * (time.perf_counter() - t):.0f} ms"); return got
DirectTools.text_ahead = text_ahead


def until(fn, s):
    end = time.time() + s
    while time.time() < end:
        if fn(): return True
        time.sleep(0.02)
    return False


def drive(claude, page, app, window, leave):
    try:
        until(lambda: page.evaluate_js("document.readyState === 'complete' && !!document.querySelector('#hello')"), 30)
        app.set_mode(True); time.sleep(3)
        paper = Path(tempfile.mkdtemp()) / "paper.txt"
        paper.write_text("\n".join(f"{i}번째 문단, 화면 아래쪽까지 이어지는 글입니다." for i in range(1, 201)), encoding="utf-8")
        began, n, bad = time.time(), 0, []
        while time.time() - began < LIMIT:
            n += 1
            note = subprocess.Popen(["notepad.exe", str(paper)])
            until(lambda: "paper" in name(u.GetForegroundWindow()), 10)
            window.expand(); time.sleep(0.5 if n % 2 else 0.1); SEEN.clear(); before = claude.asked
            app.send("이 페이지 요약해줘")
            until(lambda: claude.asked == before + 1, 20); until(lambda: app._running is None, 15)
            ok = "200번째 문단" in claude.words and not claude.pictures
            if not ok: bad.append(n)
            if not ok or n <= 2: print(f"ASIDE|{n}|{ok}|{len(claude.words)} letters, {claude.pictures} pictures|" + " ; ".join(SEEN), flush=True)
            note.kill(); note.wait(); time.sleep(0.1)
        print(f"HELD|aside|{n} times{' busy' if BUSY else ''}|{'FAIL' if bad else 'PASS'}|{len(bad)} without the text: {bad[:20]}", flush=True)
    except Exception as exc:
        print("HELD|aside|the check itself|FAIL|", type(exc).__name__, exc, flush=True)
    finally:
        leave()


burn = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count() or 4)] if BUSY else []
threading.Timer(LIMIT + 90, lambda: ([b.kill() for b in burn], os._exit(3))).start()
claude = Pretend(); app_module.App._claude = lambda self, resume: claude
app_window.run(on_ready=lambda *a: drive(claude, *a))
[b.kill() for b in burn]; sys.stdout.flush(); os._exit(0)
