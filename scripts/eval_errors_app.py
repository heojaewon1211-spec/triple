"""The installed window with a Claude Code that goes wrong in one way: what the user sees, whether 중지 works and whether the window still takes the next words."""
import json, os, sys, threading, time, traceback
sys.stdout.reconfigure(encoding="utf-8"); threading.Timer(130, lambda: os._exit(3)).start()
from triple import app as app_module, app_window
HOW = sys.argv[1]
def until(ask, s):
    end = time.time() + s
    while time.time() < end:
        got = ask()
        if got: return got
        time.sleep(.1)
    return ask()
def drive(page, app, window, leave):
    try:
        js = page.evaluate_js; until(lambda: js("!!document.querySelector('#hello')"), 60); app_module.signed_in = lambda c: True; app.set_mode(False); js("$('#setup') && ($('#setup').hidden = true); 0"); time.sleep(1)
        t = time.time(); js("$('#text').value = '이 문장은 클로드에게 하는 말'; $('#ask').requestSubmit(); 0"); until(lambda: app._running, 5); over = until(lambda: app._running is None, 45); took = time.time() - t; stopped = False
        if not over: s = time.time(); js("$('#stop') ? $('#stop').click() : 0; 0"); app.stop(); stopped = bool(until(lambda: app._running is None, 15)); took = f"stopped in {time.time() - s:.1f} s"
        time.sleep(.6); said = js("$('#talk').innerText") or ""; body = js("document.body.innerText") or ""; js("$('#text').value = '3 더하기 4는?'; $('#ask').requestSubmit(); 0"); again = bool(until(lambda: "7" in (js("$('#talk').innerText") or "")[-60:], 10))
        said = said.replace("이 문장은 클로드에게 하는 말", "", 1); print("GOT " + json.dumps({"said": said if len(said) < 400 else said[:100] + "…" + said[-100:], "over": bool(over), "stopped": stopped, "took": took, "again": again}, ensure_ascii=False), flush=True)
    except Exception: traceback.print_exc()
    finally: sys.stdout.flush(); os._exit(0)
app_window.run(on_ready=lambda *a: drive(*a))
