"""1.5.6: the watched screen saves Claude a look; what is asked again and again is offered to be done at once."""
import asyncio

import pytest
from PIL import Image

from triple.app import App
from triple.config import Config, load_config
from triple.watch import Change

from test_app import PretendHands, make, until_ended  # noqa: F401 - a fixture
from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd


# the screen is watched ---------------------------------------------------------------------------------
class Watcher:
    def __init__(self, *events, moving=False):
        self.events, self.moving = list(events), moving

    def wanted(self):
        return self

    def busy(self):
        return self.moving

    def events_since(self, moment):
        return [e for e in self.events if e.started_at > moment]

    @staticmethod
    def note(events, now):
        return "(changed)" if events else ""


def call(tool, given, watcher, live=True, **cfg):
    from test_core import RecordingOverlay
    from triple.direct import Runtime
    from triple.guard import Guard
    from triple.mcp_server import create_server

    class Scr:
        from triple.screen import Geometry

        geometry = Geometry(0, 0, 100, 100, 1.0)

        def screenshot(self):
            return Image.new("RGB", (100, 100))

    class Exec:
        def run(self, name, params):
            return "OK"

    server = create_server(Config(live=live, action_settle_ms=0, **cfg), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(Scr(), Exec(), RecordingOverlay(), Guard()))
    direct = server._triple_direct
    direct._watcher, direct._last_look = watcher, 100.0
    res = asyncio.run(server.call_tool(tool, given))
    blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
    return [b.type for b in blocks], direct


BIG, SMALL = (0, 0, 60, 60), (0, 0, 10, 10)
TYPE = ("type_text", {"text": "가"})


def test_a_big_change_comes_along_as_a_picture():
    kinds, direct = call(*TYPE, Watcher(Change(101.0, BIG, settled_at=101.5)))
    assert kinds == ["text", "image"] and direct._last_look != 100.0  # and is not sent a second time


@pytest.mark.parametrize("watcher", [Watcher(), Watcher(Change(101.0, SMALL, settled_at=101.5)),
                                     Watcher(Change(99.0, BIG, settled_at=99.5)),  # Claude has seen it
                                     Watcher(Change(101.0, BIG), moving=True)])
def test_nothing_new_sends_nothing(watcher):
    assert call(*TYPE, watcher)[0] == ["text"]


def test_it_can_be_turned_off_and_the_preview_sends_nothing():
    big = Change(101.0, BIG, settled_at=101.5)
    assert call(*TYPE, Watcher(big), screen_watch_size=0.0)[0] == ["text"]
    assert call(*TYPE, Watcher(big), live=False)[0] == ["text"]


def test_a_share_of_the_screen_only(tmp_path):
    (tmp_path / "c.toml").write_text("screen_watch_size = 5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="screen_watch_size"):
        load_config(tmp_path / "c.toml")


# what goes to Claude again and again --------------------------------------------------------------------
@pytest.fixture
def asked(make, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    a = make(hands=PretendHands())

    def ask(words, times, steps=True):
        for _ in range(times):
            a._went_to_claude(words, [{"action": "tool", "tool": "press_element", "given": {"text": "격자"}}] if steps else [])
    return a, ask


def test_three_times_is_often(asked):
    a, ask = asked
    ask("격자 켜줘", 2)
    assert a.often() == []
    ask("격자  켜줘.", 1)
    assert [(r["times"], r["can"]) for r in a.often()] == [(3, True)]


def test_one_press_and_it_is_done_at_once(asked):
    from triple.learn import Skills

    a, ask = asked
    ask("격자 켜줘", 3)
    ask("이 글 요약해줘", 4, steps=False)
    assert a.keep_often("격자 켜줘") == [{"said": "이 글 요약해줘", "times": 4, "can": False}]
    assert Skills().all()[0]["said"] == "격자 켜줘"
    with pytest.raises(ValueError):
        a.keep_often("이 글 요약해줘")


def test_secrets_and_long_requests_are_not_written(asked):
    a, ask = asked
    ask("비밀번호는 abcd1234!", 3)
    ask("아주 " * 20 + "긴 말", 3)
    assert a.often() == [] and not a._asked_path.exists()


def test_a_request_claude_did_is_written(make, tmp_path, monkeypatch):  # noqa: F811
    from triple.app import read_json

    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    press = ToolUse("mcp__triple__press_element", {"text": "격자"}, "1")
    a = make([press, ToolDone("1", True, "pressed 격자"), TextDelta("켰어요."), TurnEnd(True)])
    a.set_mode(True)
    a.send("격자 켜줘")
    until_ended(a)
    assert [r["said"] for r in read_json(a._asked_path, [])] == ["격자 켜줘"]


# settings ------------------------------------------------------------------------------------------------
def test_both_windows_have_the_switches():
    pytest.importorskip("tkinter")
    from triple.settings_window import SWITCHES

    for keys in ([k for k, *_ in SWITCHES], [k for k, *_ in App._SWITCHES]):
        assert {"early_actions", "spoken_click"} <= set(keys)


def test_the_names_are_ready_soon_after_the_first_word(tmp_path):
    from types import SimpleNamespace as NS

    from triple.ahead import Ahead

    d = NS(uia=NS(elements_in_foreground=lambda budget_s: [NS(name="저장", kind="Button")]), cfg=NS(private_app=""),
           _window_id=lambda: 1)
    t, seen = iter([10.0, 10.0, 10.0, 10.2, 10.2, 10.2]), []
    a = Ahead(NS(direct=d), lambda: Config(), run_async=lambda fn: fn(), clock=lambda: next(t))
    a.on_ready = seen.append
    a.begin()
    assert len(seen) == 1 and seen[0] >= 0
