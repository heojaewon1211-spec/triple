"""The phone app on a real or pretend Android device: installed, turned on, connected with its code, asked, forgotten.

    python scripts/phone_check.py app-debug.apk     (adb and one device; a debug build, which writes its code to the log)
"""
import re
import subprocess
import sys
import tempfile
import time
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


def main(apk: str) -> int:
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
    print(f"\n{len(failed)} failed" if failed else "\nAll good.")
    return bool(failed)


class Asks:
    """The card on the PC, which nobody sees here."""
    unanswered, said, yes = False, [], True

    def confirm(self, card, seconds, proceed):
        self.said.append(card)
        return self.yes


def work(phone: Phone) -> None:
    """Android's own apps, as Claude would use them (triple.phonehands), with the PC pretended."""
    from types import SimpleNamespace as NS

    from triple.config import Config
    from triple.phonehands import PhoneHands
    from triple.safety import SafetyGate

    card = Asks()
    pc = NS(cfg=Config(), gate=SafetyGate(), rt=NS(overlay=card), _mode_file=None, _wary_until=0.0, is_live=lambda: True, _stopped=lambda: False,
            _stop_count=lambda: 0, _heed=lambda said: None, plan=lambda: None, _note_final=lambda what: None)
    hands = PhoneHands(pc, NS(all=lambda: [phone.row]), lambda row, phones: phone)
    took: list[float] = []

    def do(*steps, picture=False):
        start = time.perf_counter()
        said, seen = hands.do(list(steps), picture)
        took.append((time.perf_counter() - start) / len(steps))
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
    said2, _ = do({"press": "OK"})
    report("Android's question whether to delete is the user's", len(card.said) == 1 and "The user declined" in said2, f"{card.said} {said2} {said}"[:900])
    do({"key": "back"}, {"key": "home"})
    said, _ = do({"swipe": [150, 500, 150, 150]})
    report("swipes", "1. OK" in said, said[:600])
    look = []
    for _ in range(20):
        start = time.perf_counter()
        phone.ask("look")
        look.append((time.perf_counter() - start) * 1000)
    print(f"       one look {sorted(look)[10]:.0f} ms; one step {sorted(took)[len(took) // 2] * 1000:.0f} ms, slowest {max(took) * 1000:.0f} ms")


def _error(phones: Phones, here: str):
    from triple.android import _Wire

    try:
        wire = _Wire(here)
        wire.say({"do": "pair", "nonce": "0" * 32, "proof": "x"})
        return wire.hear(5)
    except (OSError, ValueError) as exc:
        return exc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
