"""2.8.0: the assistant at work in the window: what it finds is said, kept or passed on, and its buttons do what they say."""

import datetime as dt
import threading
import time
from types import SimpleNamespace

import pytest

from triple import assistant, briefing, care
from triple.care import Care
from triple.nudges import Nudge, Nudges


class FakeApp:
    def __init__(self):
        self.events, self.asked, self.spoken, self.told = [], [], [], []
        self._running = None
        self._talking = self._closed = False
        self._live = True
        self._window = SimpleNamespace(in_front=lambda: self.front)
        self.front = False
        self._line = SimpleNamespace(phones=SimpleNamespace(all=lambda: [{"phone": "p1"}]), tell=lambda phone, **what: self.told.append(what["text"]))
        self.rows, self.talks = [], {}
        self._chats = SimpleNamespace(all=lambda: self.rows, get=lambda cid: self.talks[cid])

    def _cfg(self):
        return SimpleNamespace(private_app=False)

    def _emit(self, kind, **values):
        self.events.append((kind, values))

    def _say(self, sentences):
        self.spoken += sentences

    def ask_anew(self, text, note=""):
        self.asked.append(text)
        self.notes = note

    def take_up(self, cid):
        self.asked.append(("go on", cid))

    def expand(self):
        self.events.append(("expand", {}))


@pytest.fixture
def made(tmp_path, monkeypatch):
    app = FakeApp()
    world = SimpleNamespace(app=app, found=[], busy=False, idle=0.0, locked=False, toasts=[], looks=[])

    def signal(now):
        out, world.found = world.found, []
        return out

    nudges = Nudges(tmp_path / "n.json")
    nudges.set("on", True)
    nudges.set("quiet", ["00:00", "00:00"])
    nudges.set("briefing", False)
    monkeypatch.setattr("triple.phone.send", lambda text: False)
    monkeypatch.setattr("triple.schedule.schedules_path", lambda: tmp_path / "schedules.json")
    world.care = Care(app, nudges, {"x": signal}, lambda: world.busy, lambda: world.idle, lambda: world.locked,
                      lambda title, text, buttons, pressed: world.toasts.append((title, text, buttons, pressed)),
                      lambda now: world.looks.append(now) or {"calendar": True, "mail": False, "events": [{"at": "15:00", "what": "회의", "where": ""}], "mails": []})
    return world


def _n(key="a", **more):
    return Nudge("reply", key, "민수가 답을 기다려요.", who=more.pop("who", key), acts=[{"label": "답장 써 보기", "say": "답장 써 줘"}, {"label": "열기", "say": "메신저 열어줘"}], **more)


def test_said_in_the_window_and_as_a_notification(made):
    assistant.change(name="자비스", call="대표님", tone="friend")
    made.found = [_n()]
    made.care.tick()
    kind, said = made.app.events[0]
    assert kind == "nudge" and said["rows"][0]["acts"] == ["답장 써 보기", "열기"] and said["rows"][0]["text"] == "민수가 답을 기다려."
    title, text, buttons, pressed = made.toasts[0]
    assert (title, text, buttons) == ("자비스", "대표님, 민수가 답을 기다려.", ["답장 써 보기", "열기"])
    pressed(0)  # the button of the notification
    assert made.app.asked == ["답장 써 줘"] and made.care.nudges.today()[0].state == "done"
    pressed(1) if False else made.toasts[0][3](None)
    assert ("expand", {}) in made.app.events


def test_no_notification_over_its_own_window(made):
    made.app.front, made.found = True, [_n()]
    made.care.tick()
    assert made.app.events and not made.toasts


def test_away_it_goes_to_the_phone_and_is_said_when_the_user_is_back(made):
    made.idle, made.found = 900.0, [_n("a"), _n("b")]
    made.care.tick()
    assert not made.app.events and made.app.told == ["민수가 답을 기다려요."] * 2
    made.idle = 1.0
    made.care.tick()
    assert len(made.app.events) == 1 and len(made.app.events[0][1]["rows"]) == 2 and "그동안" in made.app.events[0][1]["first"] and made.toasts[0][2] == []


def test_not_while_it_works_or_a_film_runs(made):
    made.busy, made.found = True, [_n()]
    made.care.tick()
    assert not made.app.events and not made.app.told
    made.busy = False
    made.care.tick()
    assert len(made.app.events) == 1


def test_said_aloud_in_a_talk(made):
    made.app._talking, made.found = True, [_n()]
    made.care.tick()
    assert made.app.spoken == ["민수가 답을 기다려요."]


def test_a_signal_that_breaks_does_not_stop_the_others(made, capsys):
    made.care._signals["bad"] = lambda now: 1 / 0
    made.found = [_n()]
    made.care.tick()
    made.care.tick()
    assert len(made.app.events) == 1 and capsys.readouterr().err.count("looking around (bad)") == 1


def test_a_reminder_comes_at_its_time(made):
    made.found = [Nudge("soon", "k", "민수: \"3시에 보자\" 30분 전에 알려 드릴까요?", who="민수",
                        acts=[{"label": "30분 전에 알려줘", "do": "remind", "at": "2026-12-28 14:30", "task": "15:00 민수: 3시에 보자, 30분 전이라고 알려줘"}])]
    morning = dt.datetime(2026, 12, 28, 9, 0).timestamp()
    made.care.tick(morning)
    assert made.care.do(made.app.events[0][1]["rows"][0]["id"], 0) == "14:30에 알려 드릴게요."
    made.app.events.clear()
    made.care.ring(dt.datetime(2026, 12, 28, 10, 0))
    assert not made.app.events
    made.busy = True  # it does not wait
    made.care.ring(dt.datetime(2026, 12, 28, 14, 30, 5))
    assert made.app.events[0][1]["rows"][0]["text"] == "15:00 민수: 3시에 보자, 30분 전이에요."
    made.app.events.clear()
    made.care.tick(dt.datetime(2026, 12, 28, 14, 31).timestamp())
    assert not made.app.events


def test_a_task_that_broke_off_is_offered(made):
    now = time.time()
    made.app.rows = [{"id": "c1", "title": "표", "at": now - 1200}, {"id": "c2", "title": "x", "at": now - 1300}]
    made.app.talks = {"c1": {"messages": [{"role": "user", "text": "표 만들어줘"}, {"role": "triple", "parts": [], "trouble": "offline"}]}, "c2": {"messages": [{"role": "triple", "parts": []}]}}
    made.care.tick()
    row, = made.app.events[0][1]["rows"]
    assert "표 만들어줘" in row["text"] and row["acts"] == ["이어서 하기"]
    made.care.do(row["id"], 0)
    assert made.app.asked == [("go on", "c1")]
    made.app.events.clear()
    made.care.tick()
    assert not made.app.events
    made.app.talks["c1"]["messages"][-1]["trouble"] = "limit"
    made.app.rows[0]["at"] = now - 3600
    made.care.tick()
    assert not made.app.events  # the limit is not over yet


def test_a_reply_is_there_to_look_at(made):
    made.care.reply_to = lambda who, body: made.looks.append((who, body)) or "네, 오전에 보내드릴게요."
    made.found = [_n(who="김부장", more={"app": "메신저", "body": "견적서 언제 되나요?"})]
    made.care.tick()
    assert made.looks == [] and "이렇게 답할까요" not in made.app.events.pop()[1]["rows"][0]["text"]  # not before it is turned on
    made.care.nudges.set("drafts", True)
    made.found = [_n("b", who="김부장", more={"app": "메신저", "body": "견적서 언제 되나요?"})]
    made.care.tick()
    row = made.app.events.pop()[1]["rows"][0]
    assert made.looks == [("김부장", "견적서 언제 되나요?")] and row["acts"] == ["이 답장 넣기", "열기"] and "오전에 보내드릴게요" in row["text"]
    made.care.do(row["id"], 0)
    assert made.app.asked[-1].endswith("네, 오전에 보내드릴게요.") and "보내지는 말고" in made.app.asked[-1]


def test_what_it_may_do_by_itself(made, tmp_path):
    (tmp_path / "예산안.xlsx").write_text("x")
    soon = {"kind": "soon", "text": "9분 뒤 15:00 예산 회의", "who": "예산 회의", "now": True,
            "acts": [{"label": "들어가기", "do": "open", "path": "https://meet.example/a"}, {"label": "열기", "do": "open", "path": str(tmp_path / "예산안.xlsx")}]}
    habit = {"kind": "habit", "text": "평일 이맘때 \"메일 확인해줘\"를 시키셨어요. 지금 할까요?", "who": "메일 확인해줘", "acts": [{"label": "하기", "say": "메일 확인해줘"}]}
    made.found = [Nudge(key="1", **soon), Nudge(key="2", **habit)]
    made.care.tick()
    assert made.app.asked == [] and [r["state"] for r in made.app.events.pop()[1]["rows"]] == ["new", "new"]
    made.care.nudges.set("auto soon", True)
    made.care.nudges.set("auto habit", True)
    made.found = [Nudge(key="3", **soon), Nudge(key="4", **habit)]
    made.care.tick()
    rows = made.app.events.pop()[1]["rows"]
    assert "'예산안.xlsx' 열어 뒀어요" in rows[0]["text"] and rows[1]["text"].startswith("늘 하시던 때라 시작할게요") and made.app.asked == ["메일 확인해줘"]
    assert [r["state"] for r in rows] == ["done", "done"]
    made.app._running, made.found = {"id": "x"}, [Nudge(key="5", **habit)]  # never into the middle of something
    made.care.tick()
    assert made.app.asked == ["메일 확인해줘"]
    with pytest.raises(ValueError):
        made.care.nudges.set("auto reply", True)


def test_the_phone_hears_the_end_of_what_was_left_to_it(made, monkeypatch):
    waits = []
    monkeypatch.setattr(care.threading, "Timer", lambda s, do: waits.append(do) or SimpleNamespace(start=lambda: None))
    made.care.over("표 만들어줘", "만들었어요.", "", 5.0, False)
    assert not waits and not made.app.told  # short: the user sees it
    made.care.over("표 만들고 끝나면 알려줘", "만들었어요.", "", 5.0, True)
    assert made.app.told == ["\"표 만들고 끝나면 알려줘\" 다 했어요.\n\n만들었어요."] and "만들었어요" in made.care.told_lately()
    made.care.over("표 만들어줘", "", "인터넷이 끊겼어요.", 100.0, False)
    made.idle = 3.0
    waits.pop()()
    assert len(made.app.told) == 1  # they are here
    made.care.over("표 만들어줘", "", "인터넷이 끊겼어요.", 100.0, False)
    made.idle = 70.0
    waits.pop()()
    assert "끝내지 못했어요. 인터넷이 끊겼어요." in made.app.told[-1]
    made.care.nudges.set("phone", False)
    made.care.over("표 만들고 끝나면 알려줘", "", "", 5.0, True)
    assert len(made.app.told) == 2


def test_a_card_nobody_answers_goes_to_the_phone(monkeypatch):
    from triple import android

    class Aside:
        row, _phones, asked = {}, None, []

        def ask(self, do, *a, **k):
            self.asked.append((do, k.get("up"), k.get("hold")))
            return {"answer": "yes"}

        def hang_up(self): ...
        def close(self): ...

    class Card:
        unanswered = False

        def __init__(self, answers_after):
            self.over, self.said, self.after = threading.Event(), False, answers_after

        def confirm(self, card, seconds, proceed):
            return self.said if self.over.wait(self.after) else True

        def answer_card(self, ok):
            self.said = ok
            self.over.set()

    quick, late = Card(0.05), Card(5)
    assert android.ask_both(quick, None, Aside(), "", "c", "t", "b", 60, after=0.5) == "yes" and Aside.asked == []
    assert android.ask_both(late, None, Aside(), "", "c", "t", "b", 60, after=0.1) == "yes" and Aside.asked == [("confirm", 59, True)] and late.over.is_set()


def test_who_leaves_is_asked_on_the_phone_at_once(tmp_path, monkeypatch):
    from triple.runtime import asked_on, has_left, note_phone

    note_phone("", tmp_path / "m.json", True)
    assert has_left(tmp_path / "m.json") and asked_on(tmp_path / "m.json") == ""
    note_phone("", tmp_path / "m.json")
    assert not has_left(tmp_path / "m.json")


def test_what_was_asked_for_and_when(made):
    made.care.note_asked("메일 확인해줘", dt.datetime(2026, 12, 28, 9, 0))
    made.care.note_asked("비밀번호는 hunter22", dt.datetime(2026, 12, 28, 9, 0))
    made.care.note_asked("가" * 61)
    assert care.read_json(care.asked_path(), []) == [{"said": "메일 확인해줘", "at": "2026-12-28 09:00"}]


def test_the_briefing_looks_once_and_only_when_wanted(made):
    morning = dt.datetime(2026, 12, 28, 8, 0)
    assert "일정과 메일 보기" in made.care.brief(morning) and made.looks == []
    made.care.nudges.set("look_up", True)
    said = made.care.brief(morning)
    assert "15:00 회의" in said and "메일이 없어요" in said and len(made.looks) == 1
    made.care.brief(morning)
    assert len(made.looks) == 1 and briefing.today(morning)["briefed"]
    assert briefing.today(morning + dt.timedelta(days=1)) == {}


def test_the_morning_comes_by_itself_once(made):
    made.care.nudges.set("briefing", True)
    at = dt.datetime.now().replace(hour=8, minute=0, second=0)
    for _ in range(2):
        made.care.tick(at.timestamp())
        for t in threading.enumerate():
            if t.name.startswith("Thread-") and t.daemon and t is not threading.current_thread():
                t.join(2)
    assert [k for k, _ in made.app.events] == ["briefing"]


def test_programs_are_never_started_by_one_press(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(care.sys, "platform", "win32")
    monkeypatch.setattr("os.startfile", opened.append, raising=False)
    for name in ("setup.exe", "a.pdf"):
        (tmp_path / name).write_text("x")
        care._open_it(str(tmp_path / name))
    assert opened == [tmp_path, tmp_path / "a.pdf"] and care._open_it(str(tmp_path / "gone.pdf"))


def test_it_does_nothing_until_it_is_turned_on(tmp_path):
    c = Care(FakeApp(), Nudges(tmp_path / "n.json"), {}, every=0.01)
    c.start()
    assert c._thread is None
    c.nudges.set("on", True)
    c.start()
    assert c._thread is not None
    c.stop()
