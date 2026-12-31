"""2.9.0: nothing stays down after a kill, and a program that takes long to come up is waited for."""
import json
import subprocess
import sys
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


def test_a_shortcut_is_written_down_while_it_is_pressed(ex, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(ex.kb, "release", lambda k: seen.append(("up", k.vk, notes(tmp_path))))
    ex.run("key", {"text": "ctrl+a"})
    assert seen == [("up", 0x41, [[0x11, 0x41]]), ("up", 0x11, [[0x11, 0x41]])] and notes(tmp_path) == []


def test_the_watcher_lets_go_when_triple_is_gone_and_leaves_when_nothing_is_pressed(monkeypatch, tmp_path):
    lives, let = [True, True, False], []
    monkeypatch.setattr(held, "_alive", lambda pid, wait=0.0: lives.pop(0))
    monkeypatch.setattr(held, "let_go_for_the_dead", let.append)
    held.watch(5, tmp_path)
    assert let == [tmp_path] and not lives
    lives[:] = [True, False]
    held.watch(5, tmp_path, rest=-1.0)
    assert let == [tmp_path] and lives == [False]


def test_the_watcher_runs_by_itself(tmp_path):
    """Without Triple's folder on its path: python -I -S held.py."""
    over = subprocess.Popen([sys.executable, "-c", ""])
    over.wait()
    done = subprocess.run([sys.executable, "-I", "-S", held.__file__, str(over.pid), str(tmp_path)], capture_output=True, timeout=30)
    assert (done.returncode, done.stderr) == (0, b"")


def test_what_is_held_is_written_down_only_while_it_is(ex, tmp_path):
    seen = []
    ex._with_modifiers("ctrl", lambda: seen.extend(notes(tmp_path)))
    ex._while_down([CTRL], lambda: seen.extend(notes(tmp_path)), button="left")
    assert seen == [[0x11], [0x11, "left"]] and notes(tmp_path) == []

    def breaks():
        raise ActionError("stopped by the user")

    with pytest.raises(ActionError):
        ex._with_modifiers("ctrl", breaks)
    assert notes(tmp_path) == [] and ex.kb.seen[-1] == ("up", 0x11)


def test_what_a_dead_one_held_is_let_go(tmp_path):
    (tmp_path / "held-11.json").write_text('[17, "left"]')
    (tmp_path / "held-12.json").write_text("[16]")
    (tmp_path / "held-13.json").write_text("not json")
    gone = []
    assert held.let_go_for_the_dead(tmp_path, alive=lambda pid: pid == 12, let_go=gone.append) == ["left", 17] == gone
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
    monkeypatch.setattr(apps, "_begun", lambda name: [clock[0]] if starting and clock[0] else [])
    assert apps.open_and_wait("x", timeout=10.0, start=lambda t: None, name="크롬") == title and clock[0] <= at_most


def test_the_wait_has_an_end_and_a_stop_ends_it(clock, monkeypatch):
    monkeypatch.setattr(apps, "_begun", lambda name: [clock[0]] if clock[0] else [])
    assert apps.open_and_wait("x", timeout=2.0, start=lambda t: None, name="크롬") == "" and clock[0] <= 6.1
    clock[0] = 0.0
    assert apps.open_and_wait("x", timeout=10.0, start=lambda t: None, name="크롬", should_stop=lambda: clock[0] > 12) == "" and clock[0] < 12.1


def test_a_program_that_was_still_closing_is_started_once_more(clock, monkeypatch):
    """Seen with Chrome: the new one hands the order to the old one, which goes on closing."""
    starts = []
    monkeypatch.setattr(apps, "_begun", lambda name: [-9.0] if clock[0] < 12 else [])
    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "Word", **({2: "New Tab - Google Chrome"} if len(starts) > 1 and clock[0] > starts[1] + 1 else {})})
    assert "Chrome" in apps.open_and_wait("x", timeout=10.0, start=lambda t: starts.append(clock[0]), name="크롬")
    assert len(starts) == 2 and clock[0] < 14
    starts.clear()
    clock[0] = 0.0
    monkeypatch.setattr(apps, "visible_windows", lambda: {1: "Word"})
    assert apps.open_and_wait("x", timeout=10.0, start=lambda t: starts.append(clock[0]), name="크롬") == ""
    assert len(starts) == 2 and clock[0] < 23


def test_a_window_that_has_not_come_is_said():
    late = "started 크롬; its window has not come yet (wait_until or screenshot)"
    assert "아직 안 떴어요" in _with_what_came("크롬 열기", late)
    assert _with_what_came("크롬 열기", "opened 크롬: 'x' is in front") == "크롬 열기"
    direct = SimpleNamespace(cfg=SimpleNamespace(shortcuts={}), open_app=lambda name: late,
                             apps=SimpleNamespace(asked=lambda text: ("크롬", "x")))
    run = make_open_runner(direct)
    assert "아직 안 떴어요" in run("크롬 열어줘") and run.waiting and run.opened == "크롬"
