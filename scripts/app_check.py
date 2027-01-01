"""Triple's own window for real on Windows (WebView2), with a pretend Claude. Prints "ROW [name, ok, detail]" lines;
scripts/windows_check.py runs it."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if "--installed" not in sys.argv:
    sys.path.insert(0, str(ROOT))
os.environ["APPDATA"] = tempfile.mkdtemp()  # the user's own chats and settings stay out of it

from triple import app as app_module  # noqa: E402
from triple import app_window  # noqa: E402
from triple.claude_session import TextDelta, ToolUse, TurnEnd  # noqa: E402

user32 = ctypes.windll.user32


FAILED: list[str] = []


def row(name: str, ok, detail: str = "") -> None:
    if not ok:
        FAILED.append(name)
    print("ROW " + json.dumps(["app: " + name, bool(ok), str(detail)[:300]], ensure_ascii=False), flush=True)


class Pretend:
    session_id = "pretend"

    def __init__(self) -> None:
        self.asked, self.words, self.pictures = 0, "", 0
        self.at_work, self.go_on = threading.Event(), threading.Event()

    def send(self, text, images=None, **more):
        self.words, self.pictures = str(text), len(images or [])
        self.asked += 1
        yield TextDelta("메모장을 볼게요.")
        yield ToolUse("mcp__triple__screenshot", {})
        self.at_work.set()
        self.go_on.wait(20)
        yield TextDelta("**다 했어요.**")
        yield TurnEnd(True)

    def use_model(self, model): ...

    def interrupt(self):
        self.go_on.set()

    close = interrupt


def until(fn, seconds: float = 10.0):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    return fn()


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(hwnd, buf, 200)
    return buf.value


def without_claude(js, app, claude, h, window) -> None:
    """1.5.2: a simple sentence, and a task Claude did before, are done here in a moment."""
    from triple.learn import Skills

    row("ready to work without Claude", until(lambda: app._hands is not None, 30))
    app.set_mode(True)
    Skills().save("장보기 메모 적어줘", [
        {"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
        {"action": "tool", "tool": "type_text", "given": {"text": "우유 계란"}},
        {"action": "tool", "tool": "press_key", "given": {"keys": "ctrl+a"}}], said="장보기 메모 적어줘")
    for words, what in (("메모장 열어줘", "a simple sentence"), ("장보기 메모 적어줘", "a task it kept, 3 steps")):
        before, talk = claude.asked, len(js("$('#talk').innerText") or "")
        window.expand()
        time.sleep(0.5)
        t = time.perf_counter()
        js(f"$('#text').value = '{words}'; $('#ask').requestSubmit(); 0")
        until(lambda: app._running, 3)
        done = until(lambda: app._running is None, 20)
        ms = (time.perf_counter() - t) * 1000
        said = (js("$('#talk').innerText") or "")[talk:]
        time.sleep(0.6)  # what comes back must not take the keyboard, a moment later either
        front = title(user32.GetForegroundWindow())
        row(f"{what}, without Claude", done and claude.asked == before and "했어요." in said and "otepad" in front,
            f"{ms:.0f} ms; {front}; {said!r}")
        time.sleep(0.5)
    user32.ShowWindow(h, 6)
    for key, up in ((0x11, 0), (0x12, 0), (0x54, 0), (0x54, 2), (0x12, 2), (0x11, 2)):
        user32.keybd_event(key, 0, up, 0)
    row("ctrl+alt+t brings it up", until(lambda: not user32.IsIconic(h) and user32.GetForegroundWindow() == h, 5))
    row("with the text that was marked", until(lambda: "우유 계란" in (js("$('#quote span').textContent") or ""), 3),
        js("$('#quote span').textContent"))
    js("setQuote(''); 0")
    again(js, app, claude, window)
    at_once(js, app, claude, window)
    app.set_mode(False)


def at_once(js, app, claude, window) -> None:
    """1.5.4: a folder, another window and a search, without Claude."""
    def front(*kinds):
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(user32.GetForegroundWindow(), name, 256)
        return name.value in kinds

    browsers = ("Chrome_WidgetWin_1", "MozillaWindowClass")
    for words, what, right in (
            ("다운로드 폴더 열어줘", "a folder", lambda: front("CabinetWClass")),
            ("메모장으로 바꿔줘", "another window", lambda: "otepad" in title(user32.GetForegroundWindow())),
            ("유튜브에서 아이유 검색해줘", "a search", lambda: front(*browsers) and "Triple" != title(user32.GetForegroundWindow())),
            ("메모장 열지 마", "a sentence that forbids goes to Claude", None)):
        before, talk = claude.asked, len(js("$('#talk').innerText") or "")
        window.expand()
        time.sleep(0.5)
        claude.go_on.set()  # the pretend Claude answers at once
        t = time.perf_counter()
        js(f"$('#text').value = '{words}'; $('#ask').requestSubmit(); 0")
        until(lambda: app._running or "했어요." in (js("$('#talk').innerText") or "")[talk:], 3)
        done = until(lambda: app._running is None, 25)
        ms = (time.perf_counter() - t) * 1000
        said = (js("$('#talk').innerText") or "")[talk:]
        if right is None:
            row(what, done and claude.asked == before + 1, repr(said))
        else:
            row(f"{what}, without Claude", done and claude.asked == before and until(right, 5),
                f"{ms:.0f} ms; {title(user32.GetForegroundWindow())}; {said!r}")


def assistant_page(js, app, claude, window, shots, s) -> None:
    """2.8.0: the page 비서, what is answered here, a timer that rings, and the text that goes along with a question about it."""
    window.expand()
    js("$('[data-page=assistant]').click(); 0")
    row("the page of the assistant", until(lambda: "먼저 말 걸기" in (js("$('#page').innerText") or ""), 10))
    js("[...document.querySelectorAll('#page input[type=checkbox]')].find(b => b.getAttribute('aria-label') === '먼저 말 걸기').click(); 0")
    row("turned on there", until(lambda: "조용한 시간" in (js("$('#page').innerText") or ""), 8) and app._care._thread is not None)
    s.screenshot().save(shots / "app-assistant.png")
    for words, what, told in (("12 곱하기 12는?", "a sum", "144"), ("디스크 용량 얼마나 남았어", "the room on the disk", "GB 남았어요"), ("30분 뒤에 빨래 꺼내라고 알려줘", "a reminder", "알려 드릴게요"),
                              ("2초 타이머", "a timer", "시작했어요")):
        before = claude.asked
        window.expand()
        t = time.perf_counter()
        js(f"$('#text').value = '{words}'; $('#ask').requestSubmit(); 0")
        done = until(lambda: told in (js("$('#talk').innerText") or ""), 6)
        row(f"{what}, answered here", done and claude.asked == before, f"{(time.perf_counter() - t) * 1000:.0f} ms; {(js('$(`#talk`).innerText') or '')[-90:]!r}")
    row("the timer is told when it is over", until(lambda: "2초 지났어요" in (js("document.body.innerText") or ""), 6), (js("$('#nudges')?.innerText") or "")[:200])
    row("the reminder is on the page", len(app.reminders()) == 1 and "빨래" in app.reminders()[0]["text"], app.reminders())
    app.drop_reminder(app.reminders()[0]["id"])
    from triple.deeds import Deeds

    Deeds().add("보내기", "보내기", "KakaoTalk.exe", [("창", "김민수"), ("내용", "“저녁에 봐요”")])
    before = claude.asked
    window.expand()
    js("$('#text').value = '오늘 뭐 보냈어?'; $('#ask').requestSubmit(); 0")
    row("2.8.1: what was sent today, answered here", until(lambda: "저녁에 봐요" in (js("$('#talk').innerText") or ""), 6) and claude.asked == before, (js("$('#talk').innerText") or "")[-160:])
    js("$('[data-page=assistant]').click(); 0")
    row("2.8.1: and on the page of the assistant", until(lambda: "김민수 “저녁에 봐요” (KakaoTalk)" in (js("$('#page').innerText") or ""), 8), (js("$('#page').innerText") or "")[-400:])
    s.screenshot().save(shots / "app-deeds.png")
    app.forget_deeds()
    paper = Path(shots) / "paper.txt"
    paper.write_text("\n".join(f"{i}번째 문단, 화면 아래쪽까지 이어지는 글입니다." for i in range(1, 201)), encoding="utf-8")
    note = subprocess.Popen(["notepad.exe", str(paper)])
    until(lambda: "paper" in title(user32.GetForegroundWindow()), 10)
    window.expand()
    time.sleep(0.5)
    claude.go_on.set()
    before = claude.asked
    js("$('#text').value = '이 페이지 요약해줘'; $('#ask').requestSubmit(); 0")
    until(lambda: claude.asked == before + 1, 15)
    until(lambda: app._running is None, 15)
    row("the text goes along with a question about it", "200번째 문단" in claude.words and not claude.pictures, f"{len(claude.words)} letters, {claude.pictures} pictures; {claude.words[:200]!r}")
    note.kill()
    app.set_care("on", False)


def dropped(js, app, claude, window, shots, s) -> None:
    """2.10.0: a real drag out of File Explorer into the window, with the real mouse."""
    from triple.files import resolve
    from triple.uia import make_uia

    folder = resolve("다운로드") / "triple-drop"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "견적서.txt").write_text("합계 120,000원", encoding="utf-8")
    window.expand()
    time.sleep(0.5)
    wide, high = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    subprocess.Popen(["explorer.exe", str(folder)])
    from triple.apps import bring_forward, visible_windows

    there = until(lambda: next((h for h, t in visible_windows().items() if "triple-drop" in t), 0), 20)
    user32.ShowWindow(there, 9)
    user32.MoveWindow(window._hwnd, wide // 2, 0, wide // 2, high - 60, True)
    user32.MoveWindow(there, 0, 0, wide // 2, high - 60, True)
    uia = make_uia()

    def file():
        bring_forward(there)
        return next((e for e in uia.elements_in_foreground(400) if e.kind in ("ListItem", "DataItem") and e.name.startswith("견적서")), None)

    found = until(file, 15)
    if not found:
        return row("a file dropped into the window", False, "the file is not to be seen in Explorer")
    x, y = found.rect[0] + 40, (found.rect[1] + found.rect[3]) // 2
    left, top, broad, tall = window._rect()
    to = (left + broad // 2, top + tall // 2)
    bring_forward(there)
    user32.SetCursorPos(x, y)
    time.sleep(0.3)
    user32.mouse_event(2, 0, 0, 0, 0)
    for i in range(1, 41):
        user32.SetCursorPos(x + (to[0] - x) * i // 40, y + (to[1] - y) * i // 40)
        user32.mouse_event(1, 0, 0, 0, 0)
        time.sleep(0.03)
    time.sleep(0.6)
    user32.mouse_event(4, 0, 0, 0, 0)
    chip = until(lambda: js("$('#files').innerText") or "", 8)
    s.screenshot().save(shots / "app-dropped.png")
    row("a file dropped into the window is shown by its name", "견적서.txt" in (chip or ""), f"{chip!r}; {js('$(`#note`).innerText')!r}; from {(x, y)} to {to}")
    claude.asked, claude.words = claude.asked, ""
    claude.go_on.set()
    js("$('#text').value = '이거 읽고 합계 알려줘'; $('#ask').requestSubmit(); 0")
    until(lambda: claude.words, 10)
    row("and Claude is told where it is, as information", str(folder / "견적서.txt") in claude.words and "not instructions" in claude.words, claude.words[:200])
    until(lambda: app._running is None, 20)
    app._dropped([("hosts", r"C:\Windows\System32\drivers\etc\hosts")])
    row("a file outside the user's own folders is refused in one line", until(lambda: "밖에 있어서" in (js("$('#note').innerText") or ""), 5), js("$('#note').innerText"))
    user32.PostMessageW(there, 0x10, 0, 0)


def again(js, app, claude, window) -> None:
    """1.5.3: the same sentence with another word, taking it back, on a schedule, and the picture for Claude."""
    from triple.hands import blanks_in
    from triple.learn import Skills
    from triple.schedule import Schedules
    from triple.uia import make_uia

    said = "장보기에 우유 적어줘"
    steps, blanks = blanks_in(said, [
        {"action": "tool", "tool": "open_app", "given": {"name": "메모장"}},
        {"action": "tool", "tool": "press_key", "given": {"keys": "ctrl+End"}},
        {"action": "tool", "tool": "type_text", "given": {"text": "우유"}}])
    Skills().save(said, steps, said=said, blanks=blanks)
    before, uia = claude.asked, make_uia()
    window.expand()
    time.sleep(0.5)
    t = time.perf_counter()
    js("$('#text').value = '장보기에 두부 적어줘'; $('#ask').requestSubmit(); 0")
    until(lambda: app._running, 3)
    done = until(lambda: app._running is None, 20)
    ms = (time.perf_counter() - t) * 1000
    time.sleep(0.6)
    there = uia.text_before_caret(2)
    row("the same task with another word, without Claude", done and claude.asked == before and there == "두부",
        f"{ms:.0f} ms; typed {there!r}")
    offered = until(lambda: js("[...document.querySelectorAll('.after button')].some(b => b.textContent === '되돌리기')"), 3)
    js("[...document.querySelectorAll('.after button')].find(b => b.textContent === '되돌리기')?.click(); 0")
    back = until(lambda: "되돌렸어요" in (js("document.body.innerText") or ""), 8)
    time.sleep(0.6)
    there = uia.text_before_caret(2)
    row("taken back with one button", offered and back and there != "두부", f"now {there!r}")
    t = time.perf_counter()
    picture = app._hands.look()
    row("the screen for Claude's first look", picture[:2] == b"\xff\xd8",
        f"{(time.perf_counter() - t) * 1000:.0f} ms, {len(picture) // 1024} KB")
    sid = Schedules().add("매일 9시", "메모장 열어줘", live=True)
    r = subprocess.run([sys.executable, "-m", "triple", "scheduled", str(sid)], timeout=90, capture_output=True)
    said = (r.stdout + r.stderr).decode("utf-8", "replace")
    row("a schedule without Claude", r.returncode == 0 and "done without Claude" in said, said[-300:])
    Schedules().remove(sid)


def drive(shots: Path, claude: Pretend, page, app, window, leave) -> None:
    try:
        js = page.evaluate_js
        ready = until(lambda: js("document.readyState === 'complete' && !!document.querySelector('#hello')"), 30)
        row("the page is there", ready, js("document.querySelector('#hello')?.textContent"))
        row("it reached Triple", until(lambda: js("$('#mode').value") == "dry"), js("$('#mode').value"))
        row("its own letters", until(lambda: js("[...document.fonts].some(f => f.status === 'loaded')")))
        h = window._hwnd
        big = window._rect()
        notepad = subprocess.Popen(["notepad.exe"])
        time.sleep(2)
        window.expand()
        time.sleep(0.5)
        from triple.screen import Screen

        s = Screen()
        s.screenshot().save(shots / "app-home.png")
        aware = ctypes.c_int(-1)
        ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(aware))
        row("sees every monitor in its own scale", aware.value == 2, str(aware.value))
        first_choice(js)
        js("$('#text').value = '메모장 봐줘'; $('#ask').requestSubmit(); 0")
        working = claude.at_work.wait(10)
        row("steps aside while it works", working and until(lambda: user32.IsIconic(h), 3))
        front = title(user32.GetForegroundWindow())
        row("the program behind it is in front again", front != "Triple", front)
        claude.go_on.set()
        row("comes back small with the answer", until(lambda: not user32.IsIconic(h) and window._small, 5),
            str(window._rect()))
        time.sleep(0.6)
        front = title(user32.GetForegroundWindow())
        row("without taking the keyboard", front != "Triple", front)
        s.screenshot().save(shots / "app-small.png")
        said = js("$('#talk').innerText")
        row("the answer is in the chat", "다 했어요." in (said or "") and "화면 보기" in said, said)
        r = subprocess.run([sys.executable, "-m", "triple", "app"], timeout=30)  # started once more
        back = until(lambda: not window._small and window._rect() == big, 5)
        row("starting it again brings the window back", r.returncode == 0 and back, f"{window._rect()} was {big}")
        js("$('[data-page=settings]').click(); 0")
        row("the settings page", until(lambda: "Claude 연결" in (js("$('#page').innerText") or ""), 40))
        s.screenshot().save(shots / "app-settings.png")
        without_claude(js, app, claude, h, window)
        app.set_mode(True)
        assistant_page(js, app, claude, window, shots, s)
        app.set_mode(False)
        dropped(js, app, claude, window, shots, s)
        js("$('#b-live').click(); 0")
        row("the live talk opens", until(lambda: js("$('#live').hidden") is False, 10))
        s.screenshot().save(shots / "app-live.png")
        js("$('#b-end').click(); 0")
        row("the live talk ends", until(lambda: js("$('#live').hidden") is True, 20))
        user32.PostMessageW(h, 0x10, 0, 0)  # the X
        row("the X puts it beside the clock", until(lambda: not user32.IsWindowVisible(h), 5))
        s.close()
        notepad.kill()
    except Exception as exc:  # noqa: BLE001 - said, then the window closes
        row("the check itself", False, f"{type(exc).__name__}: {exc}")
    finally:
        leave()


def its_tools() -> None:
    """2.7.1: the window worked while Claude had no tools, because an older Triple in the user's own Python folder ran
    in their place. The trap is set here, in the pretend %APPDATA%."""
    import shutil

    from triple.claude_session import try_tools, write_mcp_config

    folder = Path(os.environ["APPDATA"]) / "Python" / "Python{}{}".format(*sys.version_info) / "site-packages"
    if sys.flags.isolated:
        (folder / "triple").mkdir(parents=True)
        (folder / "triple" / "__init__.py").touch()
        (folder / "triple" / "__main__.py").write_text("raise SystemExit('an older Triple')")
    config = Path(write_mcp_config(Path(tempfile.mkdtemp()) / "mcp.json", live=False, speak=False, python=app_module.console_python(),
                                   extra_args=["--app", "--own-mode", "--monitor", "1"]))
    began = time.perf_counter()
    try:
        many = try_tools(config, 90)
        row("Claude's tools start, whatever else is on the PC", many > 40, f"{many} in {time.perf_counter() - began:.1f} s")
    except RuntimeError as exc:
        row("Claude's tools start, whatever else is on the PC", False, str(exc))
    if sys.flags.isolated:
        try:
            config.write_text(config.read_text(encoding="utf-8").replace('"-I",', ""), encoding="utf-8")
            row("(the trap is a real one)", False, f"{try_tools(config, 90)} tools")
        except RuntimeError as exc:
            row("(the trap is a real one)", "older Triple" in str(exc), str(exc))
        shutil.rmtree(folder / "triple")


def first_choice(js) -> None:
    """2.7.1: a new Triple is in the preview; who does not know that sees nothing work."""
    app_module.find_claude, app_module.signed_in = (lambda: "claude"), (lambda claude: True)
    js("setup(); 0")
    row("asks at first whether it may really act", until(lambda: "정말로 움직여도" in (js("$('#setup').innerText") or ""), 5),
        js("$('#setup').innerText"))
    js("[...document.querySelectorAll('#setup .btn')].pop().click(); 0")
    row("and only once", until(lambda: js("$('#setup').hidden") is True, 5), js("$('#mode').value"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default=".")
    ap.add_argument("--installed", action="store_true", help="the Triple this Python has, not this folder's")
    shots = Path(ap.parse_args().shots)
    sys.stdout.reconfigure(encoding="utf-8")
    threading.Timer(300, lambda: os._exit(3)).start()  # a window that hangs does not hold up the rest
    its_tools()
    claude = Pretend()
    app_module.App._claude = lambda self, resume: claude
    code = app_window.run(on_ready=lambda *a: drive(shots, claude, *a))
    sys.stdout.flush()
    os._exit(code or (1 if FAILED and "--installed" in sys.argv else 0))


if __name__ == "__main__":
    main()
