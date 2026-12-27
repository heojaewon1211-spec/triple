"""The phone app on a real or pretend Android device: installed, turned on, connected with its code, asked, forgotten.

    python scripts/phone_check.py app-debug.apk     (adb and one device; a debug build, which writes its code to the log)
"""
import io
import re
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from triple.android import PORT, ASK_PORT, Phone, PhoneError, Phones, find  # noqa: E402

failed = []


def adb(*args: str, binary: bool = False):
    out = subprocess.run(["adb", *args], capture_output=True, timeout=120)
    return out.stdout if binary else (out.stdout + out.stderr).decode(errors="replace")


def report(what: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {what}" + (f"  {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        failed.append(what)


def until(fn, seconds: float = 30):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.5)
    return None


def new_code() -> str:
    adb("logcat", "-c")
    for _ in range(3):  # a key can be lost while the system is still busy with its start
        adb("shell", "input", "keyevent", "TAB")
        adb("shell", "input", "keyevent", "ENTER")
        found = until(lambda: re.findall(r"Triple\s*: code (\w{8})", adb("logcat", "-d", "-s", "Triple:I")), 8)
        if found:
            return found[-1]
        print("       no code yet: the app is started again")
        picture("phone-0-no-code.png")
        adb("shell", "am", "start", "-S", "-W", "-n", "app.triple.phone/.MainActivity")
        turn_on()
        time.sleep(3)
    return ""


def picture(name: str) -> None:
    png = adb("exec-out", "screencap", "-p", binary=True)
    Path(name).write_bytes(png)
    try:  # small, in the log as well: it can be looked at without downloading anything
        import base64
        import io

        from PIL import Image

        small = Image.open(io.BytesIO(png)).convert("RGB")
        small.thumbnail((900, 900))
        out = io.BytesIO()
        small.save(out, "JPEG", quality=60)
        print(f"PICTURE {name} {base64.b64encode(out.getvalue()).decode()}", flush=True)
    except (ImportError, OSError) as exc:
        print(f"       no picture: {exc}")


SERVICE = "app.triple.phone/app.triple.phone.Hands"


def turn_on() -> None:
    adb("shell", "settings", "put", "secure", "enabled_accessibility_services", SERVICE)
    adb("shell", "settings", "put", "secure", "accessibility_enabled", "1")


def refused(fn) -> str:
    try:
        fn()
    except PhoneError as exc:
        return str(exc)
    return ""


def main(apk: str, release: str = "") -> int:
    report("installs", "Success" in (said := adb("install", "-r", apk)), said)
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.MainActivity")
    picture("phone-1-off.png")
    adb("forward", f"tcp:{PORT}", f"tcp:{PORT}")
    here = f"127.0.0.1:{PORT}"
    phones = Phones(Path(tempfile.mkdtemp()) / "phones.json")
    def is_on():
        turn_on()  # again and again: just after the installation the system may not know the service yet
        return until(lambda: "no code" in str(_error(phones, here)), 5)

    on = bool(until(is_on, 60))
    report("answers once it is on", on, str(_error(phones, here)))
    if not on:
        picture("phone-0-not-on.png")
        print(adb("shell", "settings", "get", "secure", "enabled_accessibility_services"), adb("shell", "dumpsys", "accessibility")[:3000],
              adb("logcat", "-d", "-t", "400", "*:W")[-6000:], sep="\n--\n")
        return 1
    picture("phone-1-network.png")  # it asks for the local network
    print("       found without the permission for the local network:", bool(find(3, ["127.0.0.1"])))
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.ACCESS_LOCAL_NETWORK")
    adb("shell", "input", "keyevent", "HOME")
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.MainActivity")
    time.sleep(2)
    code = new_code()
    picture("phone-2-code.png")
    report("shows a code", bool(code), adb("logcat", "-d", "-t", "80"))
    if not code:
        return 1
    adb("emu", "redir", "add", f"udp:{ASK_PORT}:{ASK_PORT}")
    start = time.time()
    found = until(lambda: find(1, ["127.0.0.1"]), 30) or []  # the way in through the emulator opens with a delay
    print(f"       found after {time.time() - start:.1f} s")
    report("is found, with its name while the code is shown", len(found) == 1 and bool(found[0]["name"]), str(found))
    report("a wrong code is refused", "코드가 달라요" in refused(lambda: phones.pair("22222222", here)))
    row = phones.pair(code, here)
    report("the code connects it", bool(row["token"]) and phones.all() == [row])
    report("a code works once", "시간이 지났어요" in refused(lambda: phones.pair(code, here)))
    found = find(4, ["127.0.0.1"])
    report("its name is not told any more", len(found) == 1 and found[0]["phone"] == row["phone"] and not found[0]["name"], str(found))
    phone = Phone(row, phones)
    start = time.perf_counter()
    phone.ask("ping")
    first = time.perf_counter() - start
    took = []
    for _ in range(50):
        start = time.perf_counter()
        phone.ask("ping")
        took.append((time.perf_counter() - start) * 1000)
    print(f"       connecting {first * 1000:.0f} ms, one question {sorted(took)[25]:.1f} ms (through adb)")
    time.sleep(1)
    picture("phone-3-connected.png")
    report("a stranger is refused", "끊었어요" in refused(lambda: Phone({**row, "token": "0" * 64}, finder=list).ask("ping")))
    report("another key is refused", "다른 기기" in refused(lambda: Phone({**row, "key": "0" * 64}, finder=list).ask("ping")))
    work(phone)
    adb("shell", "settings", "put", "secure", "enabled_accessibility_services", '""')
    report("turned off, it is gone", bool(until(lambda: refused(lambda: phone.ask("ping")), 15)))
    turn_on()
    report("turned on again, it comes back by itself", bool(until(lambda: not refused(lambda: phone.ask("ping")))))
    phone.ask("forget me")
    report("forgotten, it is refused", "끊었어요" in refused(lambda: Phone(row, finder=list).ask("ping")))
    if release:
        released(release)
    print(f"\n{len(failed)} failed" if failed else "\nAll good.")
    return bool(failed)


class Asks:
    """The card on the PC, which nobody sees here."""
    unanswered, said, yes = False, [], True

    def confirm(self, card, seconds, proceed):
        self.said.append(card)
        if self.yes is not None:
            return self.yes
        self.over = threading.Event()
        self.unanswered = not self.over.wait(25)
        return self.there

    def answer_card(self, ok):
        self.there = ok
        self.over.set()

    over, there = threading.Event(), False


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Triple test</title><body style="font-size:20px">
<h1>Shop</h1><p><input type=password aria-label="Password" value="hunter2" style="background:#fc0;height:40px"></p>
<p><input type=text aria-label="비밀번호 보기" value="hunter3" style="background:#fc0;height:40px"></p><p><input aria-label="Note" style="height:40px"></p>
<p><button onclick="this.textContent='Gone '+Date.now()" style="height:50px;width:200px">Delete</button></p>"""


def placed(what: str, seconds: float = 12) -> list[str] | None:
    """Where the phone shows it, once it does (the app says so in a debug build)."""
    got = until(lambda: re.findall(rf"Triple\s*: place {what} (\d+) (\d+)", adb("logcat", "-d", "-s", "Triple:I")), seconds)
    return list(got[-1]) if got else None


def locked_question(phone: Phone) -> None:
    """2.8.0: the PC asks while the phone is off: a notification first, the card once it is opened."""
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.POST_NOTIFICATIONS")

    def shown() -> bool:
        return "PC에서 물어봐요" in adb("shell", "dumpsys", "notification", "--noredact")

    for how in ("on the phone", "on the PC"):
        adb("shell", "input", "keyevent", "SLEEP")
        time.sleep(1.5)
        adb("logcat", "-c")
        got, one = [], Phone(phone.row, phone._phones)
        asking = threading.Thread(target=lambda: got.append(one.ask("confirm", 60, task="pc", title="메일을 보낼까요?", body="PC에서 하는 일이에요", yes="하기", up=45, hold=True)), daemon=True)
        asking.start()
        report(f"locked: the question is a notification first ({how})", bool(until(shown, 10)))
        if how == "on the PC":
            phone.ask("answered")
        else:
            adb("shell", "input", "keyevent", "WAKEUP")
            adb("shell", "wm", "dismiss-keyguard")
            at = placed("yes", 15)
            report("opened: the card is there", bool(at))
            time.sleep(1)
            if at:
                adb("shell", "input", "tap", *at)
        asking.join(20)
        report(f"answered {how}", bool(got) and got[0].get("answer") == ("yes" if how == "on the phone" else "elsewhere"), str(got))
        report("the notification is gone", bool(until(lambda: not shown(), 5)))
        one.close()
    said = refused(lambda: phone.ask("confirm", 20, task="x", title="t", body="", up=5))
    report("work on the phone itself is not asked about while it is locked", "locked" in said, said)
    adb("shell", "input", "keyevent", "WAKEUP")
    adb("shell", "wm", "dismiss-keyguard")
    time.sleep(1)


def news(phone: Phone) -> None:
    """2.8.1: a scheduled task is done while Triple's window on the PC is closed: a notification on the phone, and at once what it missed."""
    from triple.phoneline import _kept_path, keep_for, kept_for, post

    def shown(words: str) -> bool:
        return words in adb("shell", "dumpsys", "notification", "--noredact")

    adb("shell", "input", "keyevent", "HOME")
    time.sleep(1)
    keep_for(phone.row["phone"], {"state": "done", "text": "아까 한 예약: 백업했어요", "problem": "", "news": True, "nr": time.time_ns()})
    waits = _kept_path().exists()
    heard = post("예약한 일: 메일 5개를 정리했어요", phone._phones)
    report("the result of a scheduled task is a notification", heard == 1 and bool(until(lambda: shown("메일 5개를 정리했어요"), 8)), f"heard {heard}")
    report("what it had missed was told as well, once", waits and kept_for(phone.row["phone"]) == [])


def safety(phone: Phone, hands, card: Asks) -> None:
    """멈춤, the card, apps for money and secrets, on the phone itself."""
    time.sleep(11)  # the button of the steps before is gone
    adb("logcat", "-c")
    phone.ask("key", key="home", task="one")
    time.sleep(0.5)
    at = placed("stop")
    picture("phone-5-stop.png")
    report("shows 멈춤 while it works", bool(at), adb("logcat", "-d", "-t", "60"))
    if at:
        adb("shell", "input", "tap", *at)
        time.sleep(0.5)
        said = refused(lambda: phone.ask("look", task="one"))
        report("멈춤 stops this request", "멈춤" in said, said)
        report("the next request goes on", phone.ask("look", task="two")["ok"])

    adb("shell", "am", "start", "-n", "com.google.android.deskclock/com.android.deskclock.DeskClock")  # stands in for a bank in the debug build
    time.sleep(4)
    said, seen = hands.screen(picture=True)
    report("an app for money is neither read nor pictured", "neither reads" in said and seen is None, said[:600])
    say = refused(lambda: phone.ask("press", x=100, y=300)) + refused(lambda: phone.ask("scroll", to="down")) + refused(lambda: phone.ask("open", app="com.google.android.deskclock"))
    report("nor touched, whatever the PC asks", say.count("직접 써요") == 3, say)
    phone.ask("key", key="home")

    folder = Path(tempfile.mkdtemp())
    (folder / "index.html").write_text(PAGE, encoding="utf-8")
    web = ThreadingHTTPServer(("127.0.0.1", 8123), partial(SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    adb("reverse", "tcp:8123", "tcp:8123")
    adb("shell", "echo 'chrome --disable-fre --no-default-browser-check --no-first-run' > /data/local/tmp/chrome-command-line")
    adb("shell", "am", "set-debug-app", "--persistent", "com.android.chrome")
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "http://127.0.0.1:8123/", "com.android.chrome")
    for _ in range(3):
        said, _ = hands.do([{"wait": "Delete", "seconds": 12}])
        if "No thanks" not in said:
            break
        hands.do([{"press": "No thanks"}])  # Chrome's own question at its first start
    said, seen = hands.screen(picture=True)
    ok = "Delete" in said
    report("reads a web page", ok, said[:1200])
    if seen:
        import base64

        print(f"PICTURE phone-6-page.jpg {base64.b64encode(seen).decode()}")
    if not ok:
        picture("phone-6-no-page.png")
        return
    report("what stands in password fields is not read", "hunter" not in said and said.count("the user types it") == 2, said[:1200])
    from PIL import Image

    shot = Image.open(io.BytesIO(seen)) if seen else None
    where = [t["at"] for t in hands._now["things"] if t.get("password")]
    dark = [max(shot.getpixel(((a[0] + a[2]) // 2, (a[1] + a[3]) // 2))[:3]) < 40 for a in where] if shot else []
    report("and black in the picture", dark == [True, True], f"{where} {dark}")
    said = refused(lambda: phone.ask("type", n=next(t["n"] for t in hands._now["things"] if t.get("password")), stamp=hands._now["stamp"], text="x"))
    report("nor written", "password" in said, said)
    said, _ = hands.do([{"type": "milk", "into": "Note"}])
    report("writes into a web page", "[milk]" in said, said[:900])
    locked_question(phone)
    from triple.deeds import Deeds

    Deeds().clear()
    for button, expected in (("no", "The user declined"), ("yes", "pressed Delete")):
        card.yes, card.said, got = None, [], []
        adb("logcat", "-c")
        doing = threading.Thread(target=lambda: got.append(hands.do([{"press": "Delete"}])[0]), daemon=True)
        doing.start()
        at = placed(button)
        time.sleep(1)
        picture(f"phone-7-card-{button}.png")
        other = Phone(phone.row, phone._phones)
        said = refused(lambda: other.ask("press", x=int(at[0]), y=int(at[1]))) if at else "no card"
        other.close()
        report(f"nothing is pressed while it asks ({button})", "being asked" in said, said)
        if at:
            adb("shell", "input", "tap", *at)
        doing.join(40)
        report(f"answered on the phone: {button}", bool(got) and expected in got[0] and ("Gone" in got[0]) == (button == "yes"), str(got)[:900])
        kept = Deeds().all()
        report(f"2.8.1: in the record only when it was pressed ({button})", any(r["what"] == "삭제" and r["button"] == "Delete" for r in kept) == (button == "yes"), str(kept[-2:]))
    adb("shell", "am", "force-stop", "com.android.chrome")
    web.shutdown()
    news(phone)


def work(phone: Phone) -> None:
    """Android's own apps, as Claude would use them (triple.phonehands), with the PC pretended."""
    from types import MethodType
    from types import SimpleNamespace as NS

    from triple.config import Config
    from triple.direct import DirectTools
    from triple.phonehands import PhoneHands
    from triple.safety import SafetyGate

    card, made = Asks(), []
    pc = NS(cfg=Config(), gate=SafetyGate(), rt=NS(overlay=card), _mode_file=None, _wary_until=0.0, is_live=lambda: True, _stopped=lambda: False,
            _stop_count=lambda: 0, _heed=lambda said: None, plan=lambda: None, _note_final=lambda what: None)
    pc._finals, pc._keep_finals = [], MethodType(DirectTools._keep_finals, pc)
    hands = PhoneHands(pc, NS(all=lambda: [phone.row]), lambda row, phones: phone if not made else Phone(row, phone._phones))
    made.append(hands._phone())
    took: list[float] = []

    def do(*steps, picture=False):
        start = time.perf_counter()
        said, seen = hands.do(list(steps), picture)
        took.append((time.perf_counter() - start) / len(steps))
        print(f"       {took[-1] * 1000:5.0f} ms a step: {steps}")
        return said, seen

    apps = phone.ask("apps")["apps"]
    print("       apps:", ", ".join(a["name"] for a in apps))
    said, _ = do({"key": "home"})
    report("home", "1. OK" in said, said[:600])
    said, seen = do({"open": "설정"}, picture=True)
    report("opens Settings and reads it", "1. opened" in said and said.count("\n") > 5, said[:900])
    report("a picture of it", bool(seen) and seen[:2] == b"\xff\xd8", str(seen)[:80])
    if seen:
        import base64

        print(f"PICTURE phone-4-settings.jpg {base64.b64encode(seen).decode()}")
    said, _ = do({"scroll": "down"})
    report("scrolls", "1. OK" in said and "nothing moved" not in said, said[:900])
    said, _ = do({"scroll": "up"}, {"scroll": "up"})
    said, _ = do({"press": "Network"}, {"wait": "Internet"})
    report("presses a row by its name", "1. pressed" in said and "Error" not in said, said[:900])
    inside = said.split("On the phone")[-1]
    said, _ = do({"key": "back"}, {"wait": "Search"})
    report("back", said.split("On the phone")[-1] != inside, inside + said[:900])
    said, _ = do({"press": "Search"}, {"type": "blue"})
    report("writes into a field", "wrote into" in said and "[blue]" in said, said[:900])
    said, _ = do({"type": "tooth", "add": True})
    report("writes on after it", "[bluetooth]" in said, said[:900])
    if "[bluetooth]" not in said:
        picture("phone-0-search.png")
        print(adb("logcat", "-d", "-t", "4000", "AndroidRuntime:E", "ActivityManager:I", "ActivityTaskManager:I", "*:S")[-3500:])
    said, _ = do({"type": "한글 시험"})
    report("writes Korean", "[한글 시험]" in said, said[:900])
    do({"key": "home"})
    adb("shell", "am", "start", "-a", "android.intent.action.INSERT", "-t", "vnd.android.cursor.dir/contact", "-e", "name", "Triple Test")
    time.sleep(4)
    said, _ = hands.screen()
    print("       a contact:", said[:700].replace("\n", " | "))
    adb("shell", "am", "start", "-a", "android.intent.action.DELETE", "-d", "package:app.triple.phone")  # Android's own question
    time.sleep(3)
    said, _ = hands.screen()
    card.yes, card.said = False, []
    said2, _ = do({"press": "Uninstall"})
    report("Android's question whether to delete is the user's", len(card.said) == 1 and "The user declined" in said2, f"{card.said} {said2} {said}"[:900])
    do({"key": "back"}, {"key": "home"})
    said, _ = do({"swipe": [150, 500, 150, 150]})
    report("swipes", "1. OK" in said, said[:600])
    look = []
    for _ in range(20):
        start = time.perf_counter()
        phone.ask("look")
        look.append((time.perf_counter() - start) * 1000)
    speeds(phone)
    safety(phone, hands, card)
    both_ways(phone, phone._phones)
    print(f"       one look {sorted(look)[10]:.0f} ms; one step {sorted(took)[len(took) // 2] * 1000:.0f} ms, slowest {max(took) * 1000:.0f} ms")


def both_ways(phone: Phone, phones: Phones) -> None:
    """Asking the PC from the phone, and files in both directions."""
    from triple.phoneline import PhoneLine, put

    folder, asked, stops = Path(tempfile.mkdtemp()), [], []
    line = PhoneLine(lambda *a: asked.append(a), stops.append, phones, folder=lambda: folder / "in")
    line.look()
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.POST_NOTIFICATIONS")
    time.sleep(1)

    from PIL import Image

    pic = folder / "from the pc.png"
    Image.effect_noise((900, 900), 80).save(pic)
    start = time.perf_counter()
    where = put(phone, pic)
    took = time.perf_counter() - start
    there = adb("shell", "ls", "-l", "'/sdcard/Pictures/Triple/from the pc.png'")
    report("a picture of the PC lands in the gallery", where == "Pictures/Triple/from the pc.png" and str(pic.stat().st_size) in there, f"{where} {there}")
    print(f"       {pic.stat().st_size / 1e6:.1f} MB in {took:.2f} s")
    note = folder / "note.txt"
    note.write_text("hello", encoding="utf-8")
    put(phone, note)
    report("a file lands in Download/Triple", adb("shell", "cat", "/sdcard/Download/Triple/note.txt").strip() == "hello", adb("shell", "ls", "-lR", "/sdcard/Download"))

    adb("logcat", "-c")
    # shared from another app: nothing goes before 보내기
    found = re.search(r"_id=(\d+)", adb("shell", "content", "query", "--uri", "content://media/external/images/media", "--projection", "_id"))
    adb("shell", "am", "start", "-W", "-a", "android.intent.action.SEND", "-t", "image/png", "--eu", "android.intent.extra.STREAM",
        f"content://media/external/images/media/{found[1] if found else 0}", "--es", "android.intent.extra.TEXT", "'open notepad'", "--grant-read-uri-permission",
        "-n", "app.triple.phone/.AskActivity")
    time.sleep(3)
    picture("phone-8-share.png")
    report("sharing alone sends nothing", asked == [], str(asked))
    at = placed("send")
    if at:
        adb("shell", "input", "tap", *at)
    until(lambda: asked, 20)
    ok = bool(asked) and asked[0][1] == "open notepad"
    report("asked on the phone, heard on the PC", ok, f"{asked} {at}")
    files = asked[0][2] if asked else []
    report("with the picture, whole", found is not None and [f.read_bytes() for f in files] == [pic.read_bytes()], str(files))
    who = phones.all()[0]["phone"]
    line.tell(who, state="working", asked="open notepad")
    line.tell(who, step="메모장 열기")
    time.sleep(1)
    picture("phone-9-working.png")
    line.tell(who, state="done", text="메모장을 열었어요.")
    time.sleep(1.5)
    picture("phone-9-answer.png")
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(1)
    line.tell(who, state="done", text="All done here")
    time.sleep(1.5)
    report("an answer is a notification when the window is closed", "All done here" in adb("shell", "dumpsys", "notification", "--noredact"))
    adb("shell", "am", "start", "-W", "-a", "android.intent.action.SEND", "-t", "text/plain", "--eu", "android.intent.extra.STREAM",
        "file:///data/data/app.triple.phone/shared_prefs/pcs.xml", "-n", "app.triple.phone/.AskActivity")
    time.sleep(2)
    picture("phone-9-own-file.png")
    left = adb("shell", "run-as", "app.triple.phone", "ls", "cache/going")
    report("its own files cannot be shared into it", not re.search(r"^f\d+", left, re.M), left)
    adb("shell", "input", "keyevent", "HOME")
    # a PC that sleeps leaves its connections behind: they make room
    rows, left = phones.all(), []
    try:
        for _ in range(24):
            left.append(Phone(rows[0], finder=list))
            left[-1].ask("ping", 5)
        report("connections that were left behind keep nobody out", True)
    except PhoneError as exc:
        report("connections that were left behind keep nobody out", False, f"after {len(left)}: {exc}")
    for link in left:
        link.close()
    line.tell(who, state="working")
    time.sleep(5)  # its own connection was among those that made room: it is said again after 2 s
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.AskActivity")
    time.sleep(1)
    picture("phone-9-before-anew.png")
    line.close()
    # Triple on the PC ends in the middle of it, and is started anew: the phone does not wait for ever
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.AskActivity")
    again = PhoneLine(lambda *a: None, stops.append, phones, folder=lambda: folder / "in")
    again.look()
    time.sleep(2)
    picture("phone-9-anew.png")
    adb("shell", "input", "keyevent", "HOME")
    again.close()


def speeds(phone: Phone) -> None:
    """How long steps take, and whether the answer had all that is there 1.2 s later."""
    took, whole = {}, {}

    def one(kind, do, **given):
        start = time.perf_counter()
        got = phone.ask(do, **given)
        ms = (time.perf_counter() - start) * 1000
        time.sleep(0.8)
        after = phone.ask("look")
        took.setdefault(kind, []).append(ms)
        whole.setdefault(kind, []).append(names(got, kind) == names(after, kind))
        return after

    def names(seen, kind):  # what is found for the words comes later, from elsewhere
        return [t.get("text") if kind == "type" else (t["name"], t.get("text")) for t in seen["things"] if kind != "type" or t["kind"] == "Edit"]

    def named(seen, name):
        t = next(t for t in seen["things"] if t["name"].startswith(name))
        return {"n": t["n"], "stamp": seen["stamp"]}

    settings = "com.android.settings"
    for i in range(4):
        try:
            adb("shell", "am", "force-stop", "com.google.android.settings.intelligence")
            adb("shell", "am", "force-stop", settings)
            phone.ask("key", key="home")
            seen = one("open, not running", "open", app=settings)
            one("home", "key", key="home")
            one("home, at home", "key", key="home")
            one("open, running", "open", app=settings)
            seen = one("open, in front", "open", app=settings)
            one("press a row", "press", **named(seen, "Network"))
            seen = one("back", "key", key="back")
            seen = one("press the search", "press", **named(seen, "Search"))
            field = next(t for t in seen["things"] if t["kind"] == "Edit")
            one("type", "type", text=f"blue{i}", n=field["n"], stamp=seen["stamp"])
            adb("shell", "am", "force-stop", "com.google.android.settings.intelligence")
            adb("shell", "am", "force-stop", settings)
            seen = one("open, not running", "open", app=settings)
            one("scroll", "scroll", to="down")
        except (PhoneError, StopIteration) as exc:
            print(f"       speeds, round {i}: {type(exc).__name__} {exc} {phone.ask('look')}"[:900])
    for kind, t in took.items():
        t.sort()
        print(f"SPEED {kind:20} median {t[len(t) // 2]:5.0f} ms, slowest {t[-1]:5.0f}, whole {sum(whole[kind])}/{len(t)}")
    good = [w for all_ in whole.values() for w in all_]
    report("the answers have the whole screen", len(good) >= 30 and sum(good) >= 0.85 * len(good), f"{sum(good)}/{len(good)}")
    adb("shell", "input", "keyevent", "HOME")


def released(apk: str) -> None:
    """The app as people get it: another build, so it is started and asked once as well."""
    adb("uninstall", "app.triple.phone")
    adb("logcat", "-c")
    report("the release installs", "Success" in (said := adb("install", apk)), said)
    report("and over itself, as a new version does", "Success" in (said := adb("install", "-r", apk)), said)
    adb("shell", "pm", "grant", "app.triple.phone", "android.permission.ACCESS_LOCAL_NETWORK")
    adb("shell", "am", "start", "-W", "-n", "app.triple.phone/.MainActivity")
    phones, here = Phones(Path(tempfile.mkdtemp()) / "phones.json"), f"127.0.0.1:{PORT}"

    def is_on():
        turn_on()
        return until(lambda: "no code" in str(_error(phones, here)), 5)

    report("the release answers", bool(until(is_on, 60)), str(_error(phones, here)))
    for k in ("TAB", "ENTER"):
        adb("shell", "input", "keyevent", k)
    time.sleep(3)
    picture("phone-10-release.png")
    log = adb("logcat", "-d", "-s", "Triple:V")
    report("the release writes no code into the log", "code " not in log and "place " not in log, log)
    report("nobody can look into its files", "not debuggable" in adb("shell", "run-as", "app.triple.phone", "ls", "2>&1"))


def _error(phones: Phones, here: str):
    from triple.android import _Wire

    try:
        wire = _Wire(here)
        wire.say({"do": "pair", "nonce": "0" * 32, "proof": "x"})
        return wire.hear(5)
    except (OSError, ValueError) as exc:
        return exc


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
