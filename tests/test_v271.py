"""2.7.1: Claude has its hands and eyes in Triple's window, or the user is told why not."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from tests.test_app import Session, make, until_ended  # noqa: F401 - the fixture
from tests.test_claude_session import FakeProc, delta, result
from triple import screen as screen_module
from triple.claude_session import (NO_TOOLS, OWN_SETTINGS, ClaudeSession, StillStarting, TextDelta, ToolDone, ToolUse, TurnEnd,
                                   claude_command, trouble, try_tools, write_mcp_config)

ROOT = Path(__file__).resolve().parents[1]


def init(*servers):
    return json.dumps({"type": "system", "subtype": "init", "session_id": "new",
                       "mcp_servers": [{"name": n, "status": s} for n, s in servers]})


def session(*scripts, mcp="no-such-file.json", resume=None):
    procs, scripts = [], list(scripts)

    def popen(args, **kw):
        procs.append(FakeProc(args, scripts.pop(0), None))
        return procs[-1]

    s = ClaudeSession(lambda rid: ["claude", *(["--mcp-config", mcp] if mcp else []), *(["--resume", rid] if rid else [])],
                      env={}, popen=popen, kill_tree=lambda p: p.kill(), resume=resume)
    return s, procs


# Claude without its tools --------------------------------------------------------------------------------------
def test_claude_without_tools_is_started_again_and_the_request_is_not_lost():
    s, procs = session([init(("triple", "failed")), delta("화면을 볼 수 없어요."), result()],
                       [init(("triple", "connected")), delta("메모장이 보여요."), result()], resume="old")
    said = list(s.send("화면에 뭐가 보여?"))
    assert said == [TextDelta("메모장이 보여요."), TurnEnd(True, "끝")]
    assert procs[0].killed and [p.args[-2:] for p in procs] == [["--resume", "old"]] * 2
    assert procs[0].stdin.closed and json.loads(procs[1].stdin.getvalue())["message"]["content"] == "화면에 뭐가 보여?"


def test_when_the_tools_never_start_the_user_hears_why(tmp_path):
    bad = tmp_path / "mcp.json"
    bad.write_text(json.dumps({"mcpServers": {"triple": {"command": sys.executable, "args": ["-c", "raise SystemExit('old triple: --app?')"]}}}))
    s, procs = session([init(("triple", "failed")), delta("못 봐요")], [init(("triple", "failed")), delta("못 봐요")], mcp=str(bad))
    end = list(s.send("눌러 줘"))
    assert len(procs) == 2 and len(end) == 1 and end[0].text == f"{NO_TOOLS}: old triple: --app?"
    kind, said = trouble(end[0])
    assert kind == "tools" and "old triple: --app?" in said and "화면" in said


def test_tools_that_a_policy_took_away_are_noticed_too():
    s, _ = session([init(("other", "connected"))], [init()])
    assert "정책" in trouble(list(s.send("x"))[-1])[1]


def test_a_claude_that_should_have_no_tools_is_left_alone():
    s, procs = session([init(), delta("네"), result()], mcp=None)
    assert list(s.send("안녕"))[0] == TextDelta("네") and len(procs) == 1


def test_a_long_start_is_said(monkeypatch):
    import io
    import threading

    class Slow(io.StringIO):
        def __iter__(self):
            threading.Event().wait(0.3)
            yield init(("triple", "connected")) + "\n"
            yield result() + "\n"

    monkeypatch.setattr(ClaudeSession, "LONG_START_S", 0.1)
    s, procs = session([])
    popen = s._popen
    s._popen = lambda args, **kw: (popen(args, **kw), setattr(procs[-1], "stdout", Slow()))[0]
    assert list(s.send("x")) == [StillStarting(), TurnEnd(True, "끝")]


def test_the_users_own_hooks_and_plan_mode_do_not_reach_triple():
    cmd = claude_command("m", None, "p", claude="claude")
    assert cmd[cmd.index("--permission-mode") + 1] == "default"
    assert json.loads(Path(cmd[cmd.index("--settings") + 1]).read_text())["disableAllHooks"] is True
    assert OWN_SETTINGS.name in (ROOT / "pyproject.toml").read_text(encoding="utf-8")  # it is installed as well


OLD = "raise SystemExit('an older Triple: unrecognized arguments: --app')"


@pytest.mark.parametrize("isolated", [True, False])
def test_an_older_triple_on_the_pc_does_not_take_the_place_of_the_tools(tmp_path, isolated):
    """The window ran isolated and its tools did not: they came from the user's own Python folders."""
    (tmp_path / "old" / "triple").mkdir(parents=True)
    (tmp_path / "old" / "triple" / "__init__.py").touch()
    (tmp_path / "old" / "triple" / "__main__.py").write_text(OLD)
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
            "from triple.claude_session import write_mcp_config\n"
            f"print(write_mcp_config({str(tmp_path / 'mcp.json')!r}, live=False, speak=False, extra_args=['--app', '--monitor', '1']))")
    env = {**os.environ, "PYTHONPATH": str(tmp_path / "old"), "APPDATA": str(tmp_path), "HOME": str(tmp_path)}
    path = subprocess.run([sys.executable, *(["-I"] if isolated else []), "-c", code], env=env, text=True, capture_output=True, check=True).stdout.strip()
    server = json.loads(Path(path).read_text(encoding="utf-8"))["mcpServers"]["triple"]
    assert (server["args"][0] == "-I") is isolated
    if isolated:  # this checkout need not be installed: only that the older one is not what runs
        r = subprocess.run([server["command"], "-I", "-c", "import sys; print(sys.path)"], env=env, text=True, capture_output=True)
        assert str(tmp_path / "old") not in r.stdout


def test_the_tools_can_be_tried_and_the_mode_of_the_others_stays(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from triple.runtime import read_mode, write_mode

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    write_mode("drive")
    assert try_tools(write_mcp_config(tmp_path / "mcp.json", live=False, speak=False)) > 40
    assert read_mode() == "drive"


@pytest.mark.parametrize("busy, own, mode", [(True, False, "drive"), (False, False, "dry"), (False, True, "drive")])
def test_another_triple_that_starts_does_not_turn_a_running_task_into_a_preview(tmp_path, monkeypatch, busy, own, mode):
    pytest.importorskip("mcp")
    from triple import mcp_server
    from triple.config import Config
    from triple.runtime import read_mode, write_busy, write_mode

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))

    class Server:
        class _triple_direct:
            close = staticmethod(lambda: None)

        run = staticmethod(lambda how: None)

    monkeypatch.setattr(mcp_server, "create_server", lambda *a, **k: Server)
    write_mode("drive")
    write_busy(busy)
    mcp_server.serve(Config(live=False), own_mode=own)
    assert read_mode() == mode and Server._triple_direct.own_mode is own


def test_the_windows_tools_keep_the_mode_they_were_started_with(tmp_path):
    from tests.test_core import FakeExecutor, FakeScreen, RecordingOverlay
    from triple.config import Config
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard
    from triple.runtime import write_mode

    ex = FakeExecutor()
    t = DirectTools(Config(live=True, confirm_seconds=0), lambda c: Runtime(FakeScreen(), ex, RecordingOverlay(), Guard()),
                    mode_file=tmp_path / "runtime.json")
    write_mode("dry", tmp_path / "runtime.json")  # by another Triple, a moment ago
    assert "Dry run" in t.click(5, 5)
    t.own_mode = True
    assert "Dry run" not in t.click(5, 5) and ex.calls


# the screen ----------------------------------------------------------------------------------------------------
class Mss:
    made = 0

    def __init__(self, monitors, broken=0):
        self.monitors, self.broken = monitors, broken

    def grab(self, box):
        if self.broken:
            raise OSError("BitBlt failed")
        w, h = box["width"], box["height"]
        return type("Raw", (), {"size": (w, h), "bgra": bytes(w * h * 4)})

    def close(self): ...


ALL = {"left": 0, "top": 0, "width": 64, "height": 36}


def test_a_monitor_that_is_gone_gives_way_to_the_main_one(monkeypatch, capsys):
    monkeypatch.setattr(screen_module, "open_mss", lambda: Mss([ALL, ALL]))
    s = screen_module.Screen(monitor_index=2)
    assert s.index == 1 and s.screenshot().size == (64, 36) and "monitor 2 is not there" in capsys.readouterr().err


def test_a_screen_whose_handles_died_is_opened_again(monkeypatch):
    made = [Mss([ALL, ALL], broken=1), Mss([ALL, ALL])]
    monkeypatch.setattr(screen_module, "open_mss", lambda: made.pop(0))
    assert screen_module.Screen().screenshot().size == (64, 36) and not made


@pytest.mark.parametrize("locked, words", [(True, "UAC"), (False, "BitBlt failed")])
def test_no_picture_says_why(monkeypatch, locked, words):
    monkeypatch.setattr(screen_module, "open_mss", lambda: Mss([ALL, ALL], broken=1))
    monkeypatch.setattr(screen_module, "_is_locked", lambda: locked)
    with pytest.raises(screen_module.NoPicture, match=words):
        screen_module.Screen().screenshot()


@pytest.mark.parametrize("follows", [True, False])
def test_pictures_and_clicks_follow_a_change_of_the_monitors(monkeypatch, follows):
    from tests.test_core import FakeExecutor, RecordingOverlay
    from triple import overlay
    from triple.config import Config
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard

    layout = [1]
    monkeypatch.setattr(screen_module, "_layout", lambda: tuple(layout))
    monkeypatch.setattr(screen_module, "open_mss", lambda: Mss([ALL, ALL, {**ALL, "left": 64}]) if layout == [1] else Mss([ALL, {**ALL, "width": 32}]))
    monkeypatch.setattr(overlay, "make_overlay", lambda *a, **k: RecordingOverlay())
    ex = FakeExecutor()
    t = DirectTools(Config(monitor=2, mask_passwords=False), lambda c: Runtime(screen_module.Screen(monitor_index=2), ex, RecordingOverlay(), Guard()))
    t.follow_monitors = follows
    assert t.screenshot().size == (64, 36) and not hasattr(ex, "geo")
    layout[0] = 2  # the second monitor is unplugged, the first one is smaller now
    assert t.screenshot().size == (32, 36) and (ex.geo.left, ex.geo.width) == (0, 32)


@pytest.mark.parametrize("colour, said", [((0, 0, 0), True), ((0, 0, 9), False)])
def test_a_black_picture_is_not_taken_for_a_screen(monkeypatch, colour, said):
    import asyncio

    pytest.importorskip("mcp")
    from triple.config import Config
    from triple.direct import DirectTools
    from triple.mcp_server import create_server

    monkeypatch.setattr(DirectTools, "screenshot", lambda self: Image.new("RGB", (32, 18), colour))
    monkeypatch.setattr(DirectTools, "take_note", lambda self: "")
    monkeypatch.setattr(DirectTools, "looked", lambda self: None)
    got = asyncio.run(create_server(Config()).call_tool("screenshot", {}))
    assert ("completely black" in str(got)) is said


def test_a_window_of_an_administrator_is_said_and_not_pressed_in_vain(monkeypatch):
    from tests.test_core import FakeExecutor, FakeScreen, RecordingOverlay
    from triple import apps
    from triple.config import Config
    from triple.direct import ADMIN, DirectTools, Runtime
    from triple.guard import Guard
    from triple.hands import _FAILED

    ex = FakeExecutor()
    t = DirectTools(Config(live=True, confirm_seconds=0), lambda c: Runtime(FakeScreen(), ex, RecordingOverlay(), Guard()), uia=None)
    monkeypatch.setattr(apps, "above_us", lambda hwnd: True)
    assert t.type_text("안녕") == ADMIN and t.press_key("enter") == ADMIN and not ex.calls and ADMIN.startswith(_FAILED)
    assert ADMIN in t.click(5, 5) and ex.calls  # it may be for the window beside it
    monkeypatch.setattr(apps, "above_us", lambda hwnd: False)
    assert "administrator" not in t.click(5, 5) + t.type_text("안녕")


def test_a_trembling_mouse_is_not_the_user_and_a_hand_is():
    from triple.guard import Guard

    g = Guard()
    base = 1000.0
    for i in range(200):  # ten seconds of a sensor that jumps by a pixel or two
        g.on_mouse_move(500 + i % 3, 400 - i % 2, injected=False, now=base + i * 0.05)
    assert g._last_user_input == 0
    for i in range(6):  # a slow hand
        g.on_mouse_move(500 + i * 4, 400, injected=False, now=base + 20 + i * 0.02)
    assert g._last_user_input > base + 20
    h = Guard()
    for i in range(50):  # Triple itself
        h.on_mouse_move(i * 20, 0, injected=True, now=base + i * 0.01)
    assert h._last_user_input == 0


@pytest.mark.parametrize("where", ["path", "home", "nowhere"])
def test_the_claude_app_is_not_taken_for_claude_code(tmp_path, monkeypatch, where):
    """Its installer puts a claude.exe into WindowsApps, before Claude Code on the PATH."""
    from triple.claude_session import find_claude

    name = "claude.exe" if sys.platform == "win32" else "claude"
    app, code = tmp_path / "Microsoft" / "WindowsApps", tmp_path / "npm" if where == "path" else tmp_path / ".local" / "bin"
    for folder in (app, *([code] if where != "nowhere" else [])):
        folder.mkdir(parents=True)
        for n in {name, "claude.exe"}:
            (folder / n).touch(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, [app, *([code] if where == "path" else [])])))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("APPDATA", raising=False)
    found = find_claude()
    assert found is None if where == "nowhere" else Path(found).parent == code


# the window ----------------------------------------------------------------------------------------------------
DRAWN = [ToolUse("mcp__triple__click", {}, "1"), ToolDone("1", True, "Dry run: shown on the user's screen but not executed"), TurnEnd(True, "그려 봤어요")]


def ended(a):
    return next(e for e in until_ended(a) if e["type"] == "ended")


def test_the_preview_says_that_nothing_happened_and_can_be_done_for_real(make):  # noqa: F811
    a = make(sessions=[Session([list(DRAWN)]), Session([[TurnEnd(True, "했어요")]])])
    a._live = False
    a.send("저장 눌러 줘")
    assert ended(a)["drawn"] is True
    a.really()
    assert ended(a)["drawn"] is False and a._live
    assert "저장 눌러 줘" in a._session.sent[0] and "PREVIEW" in a._session.sent[0]


def test_talk_alone_offers_nothing(make):  # noqa: F811
    a = make([TextDelta("안녕하세요"), TurnEnd(True)])
    a._live = False
    a.send("안녕")
    assert ended(a)["drawn"] is False


def test_how_it_works_is_asked_once(make, monkeypatch):  # noqa: F811
    import triple.app as app_module

    monkeypatch.setattr(app_module, "find_claude", lambda: "claude")
    monkeypatch.setattr(app_module, "signed_in", lambda c: True)
    a = make()
    a._live = a._chosen = False
    a.set_model("sonnet")
    assert a.setup()["chosen"] is False
    a.set_mode(False)
    assert a.setup()["chosen"] is True
    assert json.loads((a._folder / "app.json").read_text(encoding="utf-8"))["chosen"] is True


def test_no_hands_without_the_limits_in_the_settings(make, monkeypatch):  # noqa: F811
    import triple.app as app_module

    def broken():
        raise ValueError("config.toml: line 3")

    a = make()
    monkeypatch.setattr(app_module, "load_config", broken)
    with pytest.raises(ValueError):
        a._own_hands()


# a slow PC ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cores,gb,piece,slow", [(8, 16, .004, False), (4, 7.8, .006, False), (2, 7.8, .006, True), (4, 3.8, .006, True), (4, 7.8, .03, True)])
def test_a_slow_pc_is_known_by_its_processor_and_its_memory(monkeypatch, cores, gb, piece, slow):
    from triple import pc
    from triple.config import Config

    monkeypatch.delenv("TRIPLE_SLOW_PC")
    monkeypatch.setattr(pc, "cores", lambda: cores)
    monkeypatch.setattr(pc, "memory_gb", lambda: gb)
    monkeypatch.setattr(pc, "a_piece_s", lambda: piece)
    pc._found_slow.cache_clear()
    try:
        assert pc.is_slow(Config()) is slow
        assert pc.is_slow(Config(slow_pc="yes")) and not pc.is_slow(Config(slow_pc="no"))
    finally:
        pc._found_slow.cache_clear()


def test_on_a_slow_pc_programs_get_longer_to_come_up(tmp_path, monkeypatch):
    import triple.apps as apps
    from test_review_fixes import tools

    given = []
    monkeypatch.setattr(apps, "open_and_wait", lambda target, timeout, **k: given.append(timeout) or "메모장")
    for said in ("no", "yes"):
        monkeypatch.setenv("TRIPLE_SLOW_PC", said)
        t = tools(tmp_path, approve=True)[0]
        given.append(t._STEP_WAIT_S)
    assert given == [4.0, 10.0]


def test_a_still_screen_is_given_time_to_answer_on_a_slow_pc():
    from triple.screen import settle

    def run(looks, **more):
        t = [0.0]
        said = settle(lambda: looks(t[0]), now=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), **more)
        return said[0], round(said[1], 1)

    late = lambda at: b"a" if at < 0.6 else b"b"  # noqa: E731 - the menu comes 0.6 s after the click
    assert run(late) == (False, 0.2)
    assert run(late, quiet_ms=350, still_ms=900)[0] is True
    assert run(lambda at: b"a", quiet_ms=350, still_ms=900) == (False, 0.9)


def test_the_screen_is_watched_only_while_somebody_asks():
    import time

    from PIL import Image
    from triple.watch import ScreenWatcher

    looks = []
    w = ScreenWatcher(lambda: looks.append(1) or Image.new("L", (48, 27)), lambda: None, scale=4, fps=100)
    w.IDLE_S = 0.15
    w.start()
    try:
        time.sleep(0.5)
        so_far = len(looks)
        assert so_far > 2
        time.sleep(0.2)
        assert len(looks) == so_far
        w.wanted()
        time.sleep(0.1)
        assert len(looks) > so_far
    finally:
        w.stop()
    w._thread.join(1)
    assert not w._thread.is_alive()


def test_a_look_that_takes_long_is_followed_by_a_longer_rest():
    import time

    from PIL import Image
    from triple.watch import ScreenWatcher

    looks = []
    w = ScreenWatcher(lambda: looks.append(1) or time.sleep(0.03) or Image.new("L", (48, 27)), lambda: None, scale=4, fps=100).start()
    time.sleep(0.65)
    w.stop()
    assert len(looks) <= 4


def test_the_small_picture_shows_the_same_changes():
    from types import SimpleNamespace

    from PIL import Image
    from triple.screen import Screen
    from triple.watch import _box

    def screen(img):
        s = Screen.__new__(Screen)
        s.monitor, s._mss = {}, SimpleNamespace(grab=lambda box: SimpleNamespace(
            size=img.size, raw=bytearray(img.convert("RGBX").tobytes("raw", "BGRX")), bgra=img.convert("RGBX").tobytes("raw", "BGRX")))
        return s

    before = Image.new("RGB", (640, 360), "white")
    after = before.copy()
    after.paste((20, 20, 160), (200, 100, 280, 140))
    assert _box(screen(before).small(4), screen(after).small(4)) == (50, 25, 70, 35)
    assert screen(before)._grab({}).getpixel((0, 0)) == (255, 255, 255) and screen(after)._grab({}).getpixel((210, 110)) == (20, 20, 160)
    assert screen(before).signature() != screen(after).signature() and len(screen(after).signature()) == 48 * 27


def test_words_so_far_are_left_out_where_they_would_come_too_late():
    from triple.live import Partials

    done, took = [], [0.5]
    p = Partials(lambda a: done.append(a) or "", lambda t: None, run_async=lambda f: f(), took=lambda: took[0])
    p.feed(b"1")
    took[0] = 3.0
    p.feed(b"2")
    took[0] = 0.8
    p.feed(b"3")
    assert done == [b"1", b"3"]


def test_the_wake_model_is_not_asked_in_a_talk():
    from triple.live import WakeGate

    asked, anyway = [], [True]
    g = WakeGate(lambda a: asked.append(a) or "아무 말", run_async=lambda f: f(), counts_anyway=lambda: anyway[0])
    g.start()
    g.check(b"x")
    assert not asked and g.finish()
    anyway[0] = False
    g.start()
    g.check(b"x")
    assert asked and not g.finish()


@pytest.mark.parametrize("slow", ["no", "yes"])
def test_what_is_not_in_use_is_let_go(make, monkeypatch, slow):  # noqa: F811
    import time

    monkeypatch.setenv("TRIPLE_SLOW_PC", slow)
    a = make()[0] if isinstance(make(), tuple) else make()
    closed = []

    class Thing:
        def __init__(self, name):
            self.name = name

        def tell(self, line):
            pass

        def close(self):
            closed.append(self.name)

    def later(seconds):
        a._used = time.monotonic() - seconds
        a._tidy()

    a._ears, a._session = Thing("ears"), Thing("claude")
    a._talking = True
    later(5000)
    assert not closed  # in the middle of a talk
    a._talking = False
    later(200)
    assert not closed
    later(700)
    assert closed == (["ears", "claude"] if slow == "yes" else [])
    later(2000)
    assert closed == (["ears", "claude"] if slow == "yes" else ["ears"])


def test_the_window_opens_all_on_a_small_screen():
    from triple.app_window import page_size

    assert page_size((0, 0, 1920, 1040), 1.0) == (1160, 780)
    assert page_size((0, 0, 1366, 728), 1.0) == (1160, 712)
    assert page_size((0, 0, 1920, 1032), 1.5) == (1160, 672)


# text files, questions nobody answers ------------------------------------------------------------------------
@pytest.mark.parametrize("code", ["utf-8", "utf-8-sig", "cp949", "utf-16"])
def test_a_text_file_is_read_whatever_its_letters_are_in(tmp_path, code):
    from triple import documents

    (tmp_path / "메모.txt").write_bytes("회의는 3시\n장소는 3층\n준비물: 노트북".encode(code))
    assert documents.read(str(tmp_path / "메모.txt"), home=tmp_path) == "메모.txt: 3 line(s)\n회의는 3시\n장소는 3층\n준비물: 노트북"
    assert documents.read(str(tmp_path / "메모.txt"), "2", home=tmp_path) == "메모.txt: 3 line(s), from 2\n장소는 3층"
    with pytest.raises(ValueError):
        documents.plan(str(tmp_path / "메모.txt"), [{"replace": "3시", "with": "4시"}], home=tmp_path)


def test_a_long_text_file_comes_in_parts(tmp_path):
    import re

    from triple import documents

    lines = [f"{i} " + "가" * 90 for i in range(1, 1001)]
    (tmp_path / "a.log").write_text("\n".join(lines), encoding="utf-8")
    got, part = [], ""
    for _ in range(9):
        said = documents.read(str(tmp_path / "a.log"), part, home=tmp_path).split("\n")
        more = re.search(r'"(\d+-)"$', said[-1])
        got += [x for x in said[1:-1 if more else None] if x]
        if not more:
            break
        part = more.group(1)
    assert got == lines
    (tmp_path / "one.json").write_text("x" * 50000, encoding="utf-8")
    said = documents.read(str(tmp_path / "one.json"), home=tmp_path)
    assert "x" * 1000 in said and len(said) < 21000 and said.endswith('"2-"')


def test_a_question_that_ran_out_is_not_called_a_no(tmp_path):
    from test_review_fixes import tools

    t, _, overlay = tools(tmp_path, approve=False)
    assert t._not_agreed("보내기").startswith("The user declined: 보내기")
    overlay.unanswered = True
    assert t._not_agreed("보내기").startswith("The user did not answer: 보내기. It was not done")


def test_steps_end_at_a_question_nobody_answered(tmp_path):
    from test_review_fixes import tools

    t, ex, _ = tools(tmp_path, approve=True)
    t.press_element = lambda text, wait_s=0: "The user did not answer: press 보내기 (보내기). It was not done."
    said = t.do_steps([{"action": "press_element", "text": "보내기"}, {"action": "press_key", "keys": "Return"}])
    assert "steps 2-2 were not done" in said and not ex.calls
