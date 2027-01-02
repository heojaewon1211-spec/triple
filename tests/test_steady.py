"""2.10.0: one program that does not answer does not end what Triple was watching for, and a step whose window went away is not clicked where it was."""
from types import SimpleNamespace as NS

import pytest

from triple import learn
from triple.uia import WindowsUIA
from triple.watchfor import TextWatch, wait_and_run


def watched(*windows):
    """A pretend desktop: each window is a list of names, or an exception it answers with."""
    wins = [NS(IsOffscreen=False, ProcessId=n, rows=rows) for n, rows in enumerate(windows)]
    uia = WindowsUIA(auto=NS(GetRootControl=lambda: NS(GetChildren=lambda: wins)))
    uia._process_path = lambda pid: f"app{pid}.exe"

    def all_at_once(win, most):
        if isinstance(win.rows, Exception):
            raise win.rows
        return [NS(name=n, hidden=False, kind="Text", is_password=False, automation_id="") for n in win.rows]
    uia._all_at_once = all_at_once
    return uia, wins


def test_words_are_seen_beside_a_window_that_does_not_answer():
    uia, wins = watched(["메모"], OSError(-2146233083), ["대기"])
    watch = TextWatch({"text": "완료"}, uia.texts_on_screen)
    assert watch.look() == ""
    wins[2].rows = ["내려받기 완료"]
    assert watch.look() == "완료"


def test_a_window_that_answers_again_says_nothing_new():
    uia, wins = watched(["설치 완료"])
    watch = TextWatch({"text": "완료"}, uia.texts_on_screen)
    wins[0].rows = OSError("timeout")
    assert watch.look() == "" and uia.texts_on_screen() == ["설치 완료"]
    wins[0].rows = ["설치 완료"]
    assert watch.look() == ""  # it had been there all the time
    wins[0].rows = ["설치 완료", "검사 완료"]
    assert watch.look() == "완료"


class Store:
    def __init__(self, turns):
        self.turns = turns

    def get(self, sid):
        self.turns -= 1
        return {"when": {"what": "text", "text": "완료"}, "made": 1} if self.turns >= 0 else None

    def gone(self, sid, made):
        return True


def test_a_look_that_fails_is_tried_again_and_the_user_is_told():
    looks = [[], OSError("COMError"), OSError("COMError"), ["완료"]]

    def texts():
        now = looks.pop(0) if looks else ["완료"]
        if isinstance(now, Exception):
            raise now
        return now
    told = []
    assert wait_and_run(1, Store(9), lambda item, what: told.append(what), texts=texts, sleep=lambda _: None) == 1 and told == ["완료"]


def test_the_first_look_may_fail_too_but_no_eyes_at_all_is_said():
    looks = [OSError("busy"), ["완료"], ["완료", "또 완료"]]

    def texts():
        now = looks.pop(0)
        if isinstance(now, Exception):
            raise now
        return now
    watch = TextWatch({"text": "완료"}, texts)
    assert watch.look() == "" and watch.look() == "완료"
    with pytest.raises(RuntimeError):
        TextWatch({"text": "완료"}, lambda: (_ for _ in ()).throw(RuntimeError("화면을 지켜보려면 …")))


def test_a_button_that_went_away_between_two_looks_is_not_clicked(monkeypatch):
    clicked, looks = [], [("by name", (10, 10)), ("", "'저장' was not found")]
    monkeypatch.setattr(learn, "_find", lambda s, d: looks.pop(0))
    monkeypatch.setattr(learn, "_not_there", lambda s, d: "")
    monkeypatch.setattr(learn, "_in_window", lambda want, now: True)
    direct = NS(window_in_front=lambda: "앱", press_element=lambda name: "No element named '저장'", click=lambda *a, **k: clicked.append(a) or "OK", screen_to_shot=lambda x, y: (x, y), settle=lambda: None)
    said = learn.replay([{"action": "click", "name": "저장", "window": "앱", "x": 10, "y": 10}], direct)
    assert not clicked and "not done, '저장' was not found" in said and "stopped at step 1/1" in said
    looks[:] = [("by name", (10, 10)), ("by place", (12, 12))]  # still there, only its name cannot be pressed
    assert "done: 1/1" in learn.replay([{"action": "click", "name": "저장", "window": "앱", "x": 10, "y": 10}], direct) and clicked == [(12, 12)]


def test_a_window_that_was_only_there_for_a_moment_does_not_keep_the_real_one_back(monkeypatch):
    from triple import apps

    looks = [{1: "제어판"}, {1: "제어판", 2: "시작 중"}, {1: "제어판", 2: "시작 중"}, {1: "제어판", 3: "Chrome"}]
    monkeypatch.setattr(apps, "visible_windows", lambda: looks.pop(0) if len(looks) > 1 else looks[0])
    monkeypatch.setattr(apps, "front_window", lambda: 1)
    monkeypatch.setattr(apps, "bring_forward", lambda h: h == 3)
    monkeypatch.setattr(apps.time, "sleep", lambda s: None)
    assert apps.open_and_wait("x", start=lambda t: None) == "Chrome"
