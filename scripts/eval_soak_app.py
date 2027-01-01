"""The installed window with a pretend Claude, asked something every few seconds for hours."""
import json, os, random, sys, tempfile, threading, time, traceback
os.environ["APPDATA"] = tempfile.mkdtemp()
from triple import app as app_module, app_window
from triple.claude_session import TextDelta, ToolUse, TurnEnd
sys.stdout.reconfigure(encoding="utf-8")
MINUTES = float(sys.argv[1])
class Pretend:
    session_id = "pretend"; asked = 0
    def send(self, text, images=None, **more):
        self.asked += 1
        for i in range(12):
            time.sleep(0.02); yield TextDelta(f"{self.asked}번째 답, 문장 {i}. **굵게** `코드` 그리고 조금 긴 글입니다. ")
            if i in (3, 7): yield ToolUse("mcp__triple__list_elements", {})
        yield TextDelta(f"\n\n끝 {self.asked}."); yield TurnEnd(True)
    def use_model(self, m): ...
    def interrupt(self): ...
    def close(self): ...
def until(ask, s):
    end = time.time() + s
    while time.time() < end:
        got = ask()
        if got: return got
        time.sleep(0.05)
    return ask()
def drive(claude, page, app, window, leave):
    bad, asked, took = [], 0, {"here": [], "claude": []}
    try:
        js = page.evaluate_js; until(lambda: js("document.readyState === 'complete' && !!document.querySelector('#hello')"), 60)
        app_module.find_claude, app_module.signed_in = (lambda: "claude"), (lambda c: True)
        app.set_mode(True); js("$('#setup') && ($('#setup').hidden = true); 0"); app.set_care("on", True); until(lambda: app._hands is not None, 60)
        began = time.time(); last = began
        here = [("12 곱하기 {n}은?", lambda n: str(12 * n)), ("오늘 며칠이야?", lambda n: "일"), ("{n} 더하기 7은?", lambda n: str(n + 7)), ("디스크 용량 얼마나 남았어", lambda n: "GB"), ("컴퓨터 사양 알려줘", lambda n: "GB"), ("{n}분 타이머", lambda n: "시작")]
        while time.time() - began < MINUTES * 60:
            asked += 1; n = asked % 90 + 2; local = asked % 2
            say, want = random.choice(here) if local else ("이 문장은 클로드에게 {n}", None)
            say = say.replace("{n}", str(n)); before = claude.asked; window.expand()
            old = len(js("$('#talk').innerText") or ""); t = time.perf_counter()
            js("$('#text').value = " + json.dumps(say) + "; $('#ask').requestSubmit(); 0")
            ok = until(lambda: (want(n) if local else f"끝 {before + 1}.") in (js("$('#talk').innerText") or "")[old:].replace(",", "") and app._running is None, 25)
            took["here" if local else "claude"].append((time.time() - began, time.perf_counter() - t))
            if not ok or local and claude.asked != before: bad.append((round((time.time() - began) / 60, 1), say, (js("$('#talk').innerText") or "")[old:][-150:])); print("BAD", bad[-1], flush=True)
            if "타이머" in say:
                for r in app.reminders(): app.drop_reminder(r["id"])
            if asked % 7 == 0:
                for name in ("assistant", "settings", "skills", "schedules"): js(f"document.querySelector('[data-page={name}]')?.click(); 0"); time.sleep(0.3)
            if asked % 30 == 0: js("$('#b-new').click(); 0"); until(lambda: not (js("$('#talk').innerText") or "").strip(), 5); time.sleep(0.3)
            if asked % 10 == 0: window.step_aside(); time.sleep(0.4); window.come_back(); time.sleep(0.4)
            time.sleep(random.uniform(1.0, 4.0))
        print(f"\nSOAK window: {asked} questions in {(time.time() - began) / 60:.0f} min, {len(bad)} wrong; chats kept {len(app.chats())}; threads {threading.active_count()}")
        for k, v in took.items():
            s = sorted(x for _, x in v); a = sorted(x for t, x in v if t < 900); b = sorted(x for t, x in v if t > MINUTES * 60 - 900)
            print(f"TIME {k}: {len(s)}, median {1000 * s[len(s) // 2]:.0f} ms, 95% {1000 * s[int(.95 * (len(s) - 1))]:.0f}, slowest {s[-1]:.2f} s; first 15 min {1000 * a[len(a) // 2]:.0f}, last 15 min {1000 * b[len(b) // 2] if b else 0:.0f}", flush=True)
    except Exception: traceback.print_exc()
    finally: sys.stdout.flush(); leave()
claude = Pretend(); app_module.App._claude = lambda self, resume: claude
code = app_window.run(on_ready=lambda *a: drive(claude, *a)); sys.stdout.flush(); os._exit(code or 0)
