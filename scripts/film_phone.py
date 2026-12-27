"""Records the phone app on an emulator for a demo film: the phone, the app and every step on it are real; the PC's
part is Triple's own code on this machine, and what Claude decides is written down here."""
import base64
import re
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import MethodType
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent))
import phone_check as pc  # noqa: E402

adb, until, placed = pc.adb, pc.until, pc.placed
BEGAN = [0.0]


def at(what):
    print(f"AT {time.time() - BEGAN[0]:.2f} {what}", flush=True)


class Film:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.p = subprocess.Popen(["adb", "shell", "screenrecord", "--size", "720x1600", "--bit-rate", "6000000", f"/sdcard/{self.name}.mp4"])
        time.sleep(1.2)
        BEGAN[0] = time.time()
        print("FILM", self.name, flush=True)

    def __exit__(self, kind, exc, tb):
        if exc:
            print("BROKE", self.name, repr(exc), flush=True)
        time.sleep(1)
        adb("shell", "pkill", "-INT", "screenrecord")
        self.p.wait(20)
        time.sleep(1)
        adb("pull", f"/sdcard/{self.name}.mp4", f"{self.name}.mp4")
        data = Path(f"{self.name}.mp4").read_bytes()
        text = base64.b64encode(data).decode()
        print(f"BEGIN-VIDEO {self.name}")
        for i in range(0, len(text), 8000):
            print(text[i:i + 8000])
        print("END-VIDEO", flush=True)
        return True


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>사진첩</title>
<style>body{font:18px sans-serif;margin:24px;background:#fff;color:#141a24}div{height:150px;border-radius:16px;margin:12px 0}
button{font-size:18px;padding:16px 28px;border:0;border-radius:14px;background:#141a24;color:#fff}</style>
<h1>사진 2장</h1><div style="background:#0b857a"></div><div style="background:#e8b04a"></div>
<button onclick="document.querySelectorAll('div').forEach(d=>d.remove());document.querySelector('h1').textContent='사진 0장';this.remove()">모두 삭제</button>"""


def main(apk):
    from triple.android import Phone, Phones
    from triple.config import Config
    from triple.direct import DirectTools
    from triple.phonehands import PhoneHands
    from triple.phoneline import PhoneLine
    from triple.safety import SafetyGate

    __import__("socket").gethostname = lambda: "내 노트북"
    print(adb("shell", "getprop", "persist.sys.locale"), adb("shell", "getprop", "ro.product.locale"), adb("shell", "wm", "size"))
    time.sleep(25)  # the language is changed at the start, and Android starts its own half again for it
    until(lambda: "1" in adb("shell", "getprop", "sys.boot_completed") and "package:" in adb("shell", "pm", "path", "android"), 120)
    print(until(lambda: "Success" in adb("install", "-r", apk), 120))
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.ACCESS_LOCAL_NETWORK")
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.POST_NOTIFICATIONS")
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.MainActivity")
    adb("forward", f"tcp:{pc.PORT}", f"tcp:{pc.PORT}")
    here = f"127.0.0.1:{pc.PORT}"
    phones = Phones(Path(tempfile.mkdtemp()) / "phones.json")
    until(lambda: (pc.turn_on(), until(lambda: "no code" in str(pc._error(phones, here)), 5))[1], 60)
    adb("shell", "input", "keyevent", "HOME")
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.MainActivity")
    time.sleep(3)
    code = pc.new_code()
    print("code", bool(code))
    phones.pair(code, here)
    row = phones.all()[0]
    phone = Phone(row, phones)
    card = pc.Asks()
    fake = NS(cfg=Config(), gate=SafetyGate(), rt=NS(overlay=card), _mode_file=None, _wary_until=0.0, is_live=lambda: True, _stopped=lambda: False,
              _stop_count=lambda: 0, _heed=lambda said: None, plan=lambda: None, _note_final=lambda what: None)
    fake._finals, fake._keep_finals = [], MethodType(DirectTools._keep_finals, fake)
    hands = PhoneHands(fake, NS(all=lambda: [phone.row]), lambda row, phones: phone)

    def do(*steps):
        at(f"start {steps}")
        said, _ = hands.do(list(steps))
        at("done " + said[:500].replace("\n", " | "))
        return said

    def tap_yes(button="yes"):
        spot = placed(button, 15)
        at(f"card {spot}")
        time.sleep(2.2)
        if spot:
            adb("shell", "input", "tap", *spot)
            at("tapped")

    def sure(step):
        card.yes, card.said = None, []
        adb("logcat", "-c")
        t = threading.Thread(target=tap_yes, daemon=True)
        t.start()
        said = do(step)
        t.join(20)
        card.yes = True
        return said

    adb("shell", "input", "keyevent", "HOME")
    time.sleep(12)
    with Film("settings"):
        time.sleep(1.5)
        do({"open": "설정"})
        time.sleep(0.8)
        said = do({"press": "디스플레이"})
        if "Error" in said.split("\n")[0] or "No " in said.split("\n")[0]:
            do({"scroll": "down"})
            said = do({"press": "디스플레이"})
        time.sleep(1.2)
        print("SEEN", hands.screen()[0][:2500])
        do({"press": "어두운 테마"})
        time.sleep(3)
        do({"key": "home"})
        time.sleep(1.5)
    adb("shell", "cmd", "uimode", "night", "no")
    time.sleep(3)
    folder = Path(tempfile.mkdtemp())
    (folder / "index.html").write_text(PAGE, encoding="utf-8")
    web = ThreadingHTTPServer(("127.0.0.1", 8123), partial(SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    adb("reverse", "tcp:8123", "tcp:8123")
    adb("shell", "echo 'chrome --disable-fre --no-default-browser-check --no-first-run' > /data/local/tmp/chrome-command-line")
    adb("shell", "am", "set-debug-app", "--persistent", "com.android.chrome")
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "http://127.0.0.1:8123/", "com.android.chrome")
    for _ in range(3):
        said, _x = hands.do([{"wait": "모두 삭제", "seconds": 12}])
        if "모두 삭제" in said and "사진 2장" in said:
            break
        for no in ("나중에", "No thanks", "사용 안함", "아니요"):
            hands.do([{"press": no}])
    print("SEEN", hands.screen()[0][:1500])
    with Film("card"):
        time.sleep(1)
        sure({"press": "모두 삭제"})
        time.sleep(3)
    adb("shell", "am", "force-stop", "com.android.chrome")
    adb("shell", "input", "keyevent", "HOME")

    asked = []
    line = PhoneLine(lambda *a: asked.append(a), lambda *a: None, phones, folder=lambda: folder / "in")
    line.look()
    time.sleep(10)
    who = phones.all()[0]["phone"]
    adb("logcat", "-c")
    with Film("ask"):
        adb("shell", "am", "start", "-W", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT",
            "'다운로드 폴더 정리해 줘'", "-n", "app.triple.phone/.AskActivity")
        time.sleep(4)
        spot = placed("send", 8)
        at(f"send {spot}")
        time.sleep(1)
        if spot:
            adb("shell", "input", "tap", *spot)
        else:
            print(adb("shell", "logcat", "-d", "-s", "Triple:I")[-1500:])
        until(lambda: asked, 15)
        at(f"asked {bool(asked)}")
        line.tell(who, state="working", asked="다운로드 폴더 정리해 줘")
        time.sleep(0.8)
        line.tell(who, step="폴더 보기: 다운로드")
        time.sleep(1.8)
        line.tell(who, step="파일 9개 옮기기")
        time.sleep(2.5)
        line.tell(who, state="done", text="파일 9개를 정리했어요. 문서 3개, 사진 4개, 영상 2개예요.")
        at("answered")
        time.sleep(4)
        adb("shell", "input", "keyevent", "HOME")
        time.sleep(1.5)
        adb("shell", "cmd", "statusbar", "expand-notifications")
        time.sleep(3)
        adb("shell", "cmd", "statusbar", "collapse")
    line.close()


main(sys.argv[1])
