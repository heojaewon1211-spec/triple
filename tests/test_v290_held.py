"""2.9.0: nothing stays down after a kill, and a program that takes long to come up is waited for."""
import json
from types import SimpleNamespace

import pytest

from triple import actions, apps, held
from triple.actions import ActionError, Executor
from triple.instant import make_open_runner
from triple.reflex import _with_what_came


class Code(SimpleNamespace):
    def _parameters(self, down):
        return {"dwFlags": 0 if down else 2, "wVk": self.vk, "wScan": self.vk + 100}


CTRL, A = Code(vk=0x11, char=None), Code(vk=0x41, char="a")


class Board:
    def __init__(self):
        self.seen = []

    def press(self, k):
        self.seen.append(("down", k.vk))

    def release(self, k):
        self.seen.append(("up", k.vk))


@pytest.fixture
def ex(monkeypatch, tmp_path):
    monkeypatch.setattr(actions, "parse_combo", lambda text: {"ctrl+a": [CTRL, A], "ctrl": [CTRL]}[text])
    monkeypatch.setattr(actions, "_is_a_letter", lambda keys: False)
    monkeypatch.setattr(held, "_folder", lambda: tmp_path)
    ex = Executor(None, mouse=object(), keyboard=Board())
    ex.batch_typing = True
    return ex


def notes(folder):
    return [json.loads(n.read_text()) for n in folder.glob("held-*.json")]


def test_a_shortcut_goes_to_windows_in_one_call(ex, monkeypatch):
    calls = []
    monkeypatch.setattr(actions, "_send_keys", lambda events: calls.append(events) or len(events))
    ex.run("key", {"text": "ctrl+a", "repeat": 2})
    assert calls == [[(0x11, 0x75, 0), (0x41, 0xA5, 0), (0x41, 0xA5, 2), (0x11, 0x75, 2)]] * 2 and ex.kb.seen == []


def test_keys_windows_took_only_in_part_are_let_go(ex, monkeypatch):
    calls = []
    monkeypatch.setattr(actions, "_send_keys", lambda events: calls.append(events) or (1 if len(calls) == 1 else len(events)))
    with pytest.raises(ActionError):
        ex.run("key", {"text": "ctrl+a"})
    assert [e[2] for e in calls[1]] == [2, 2]


def test_what_is_held_is_written_down_only_while_it_is(ex, tmp_path):
    seen = []
    ex._with_modifiers("ctrl", lambda: seen.extend(notes(tmp_path)))
    ex._while_down([CTRL], lambda: seen.extend(notes(tmp_path)), button=True)
    assert seen == [[0x11], [0x11, held.BUTTON]] and notes(tmp_path) == []

    def breaks():
        raise ActionError("stopped by the user")

    with pytest.raises(ActionError):
        ex._with_modifiers("ctrl", breaks)
    assert notes(tmp_path) == [] and ex.kb.seen[-1] == ("up", 0x11)


def test_what_a_dead_one_held_is_let_go(tmp_path):
    (tmp_path / "held-11.json").write_text(f'[17, "{held.BUTTON}"]')
    (tmp_path / "held-12.json").write_text("[16]")
    (tmp_path / "held-13.json").write_text("not json")
    gone = []
    assert held.let_go_for_the_dead(tmp_path, alive=lambda pid: pid == 12, let_go=gone.append) == [held.BUTTON, 17] == gone
    assert [n.name for n in tmp_path.glob("held-*")] == ["held-12.json"]


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(apps, "time", SimpleNamespace(monotonic=lambda: now[0], time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    monkeypatch.setattr(apps, "front_window", lambda: 1)
    monkeypatch.setattr(apps, "bring_forward", lambda h: True)
    monkeypatch.setattr(apps, "_another", lambda h, name: False)
    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "Word", **({2: "Google Chrome"} if now[0] > 24 else {})})
    return now


@pytest.mark.parametrize("starting, title, at_most", [(True, "Google Chrome", 24.1), (False, "", 10.1)])
def test_a_slow_program_is_waited_for_while_it_is_starting(clock, monkeypatch, starting, title, at_most):
    monkeypatch.setattr(apps, "_starting", lambda name, since: starting)
    assert apps.open_and_wait("x", timeout=10.0, start=lambda t: None, name="크롬") == title and clock[0] <= at_most


def test_the_wait_has_an_end_and_a_stop_ends_it(clock, monkeypatch):
    monkeypatch.setattr(apps, "_starting", lambda name, since: True)
    assert apps.open_and_wait("x", timeout=2.0, start=lambda t: None, name="크롬") == "" and clock[0] <= 6.1
    clock[0] = 0.0
    assert apps.open_and_wait("x", timeout=10.0, start=lambda t: None, name="크롬", should_stop=lambda: clock[0] > 12) == "" and clock[0] < 12.1


def test_a_window_that_has_not_come_is_said():
    late = "started 크롬; its window has not come yet (wait_until or screenshot)"
    assert "아직 안 떴어요" in _with_what_came("크롬 열기", late)
    assert _with_what_came("크롬 열기", "opened 크롬: 'x' is in front") == "크롬 열기"
    direct = SimpleNamespace(cfg=SimpleNamespace(shortcuts={}), open_app=lambda name: late,
                             apps=SimpleNamespace(asked=lambda text: ("크롬", "x")))
    run = make_open_runner(direct)
    assert "아직 안 떴어요" in run("크롬 열어줘") and run.waiting and run.opened == "크롬"
