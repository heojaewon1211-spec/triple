"""0.3.0: scheduled tasks ("매일 9시에 메일 정리해줘"), run by Windows Task Scheduler on the user's plan."""
import datetime as dt

import pytest

from triple.schedule import Schedules, parse_when, register_script, unregister_script

NOW = dt.datetime(2026, 12, 22, 10, 0)  # a Tuesday


@pytest.mark.parametrize("text,want", [
    ("매일 9시", {"kind": "daily", "time": "09:00"}),
    ("매일 오후 3시 30분", {"kind": "daily", "time": "15:30"}),
    ("평일 오전 8시 반", {"kind": "weekly", "days": ["MON", "TUE", "WED", "THU", "FRI"], "time": "08:30"}),
    ("매주 월요일 09:00", {"kind": "weekly", "days": ["MON"], "time": "09:00"}),
    ("주말 10시", {"kind": "weekly", "days": ["SAT", "SUN"], "time": "10:00"}),
    ("매주 월, 수, 금 7시", {"kind": "weekly", "days": ["MON", "WED", "FRI"], "time": "07:00"}),
    ("내일 9시", {"kind": "once", "at": "2026-12-23 09:00"}),
    ("오늘 오후 11시", {"kind": "once", "at": "2026-12-22 23:00"}),
    ("12월 24일 오후 3시", {"kind": "once", "at": "2026-12-24 15:00"}),
    ("1월 2일 9시", {"kind": "once", "at": "2027-01-02 09:00"}),  # already past this year: next year
    ("2026-12-31 18:00", {"kind": "once", "at": "2026-12-31 18:00"}),
    ("daily 07:15", {"kind": "daily", "time": "07:15"}),
    ("weekdays 9:00", {"kind": "weekly", "days": ["MON", "TUE", "WED", "THU", "FRI"], "time": "09:00"}),
    ("오후 12시", {"kind": "daily", "time": "12:00"}),
    ("오전 12시", {"kind": "daily", "time": "00:00"}),
])
def test_when(text, want):
    assert parse_when(text, now=NOW) == want


@pytest.mark.parametrize("text", ["언젠가", "매일", "25시", "오늘 9시"])  # no time; bad hour; already past
def test_unclear_or_past_times_are_refused(text):
    with pytest.raises(ValueError):
        parse_when(text, now=NOW)


def test_schedules_are_stored_and_removed(tmp_path):
    s = Schedules(tmp_path / "schedules.json")
    a = s.add("매일 9시", "메일 정리해줘", live=False, now=NOW)
    b = s.add("평일 6시", "오늘 일정 알려줘", live=True, now=NOW)
    assert [x["id"] for x in s.all()] == [a, b] and s.get(b)["live"] is True
    assert s.get(a)["when"] == {"kind": "daily", "time": "09:00"} and s.get(a)["said"] == "매일 9시"
    assert s.remove(a) and not s.remove(a)
    assert [x["id"] for x in Schedules(tmp_path / "schedules.json").all()] == [b]


def test_a_secret_in_a_task_is_refused(tmp_path):
    with pytest.raises(ValueError):
        Schedules(tmp_path / "s.json").add("매일 9시", "비밀번호는 abc123 으로 로그인", now=NOW)


def test_the_task_scheduler_script_is_safe_and_complete():
    script = register_script(7, {"kind": "weekly", "days": ["MON", "FRI"], "time": "09:00"},
                             python=r"C:\Program Files\Tri'ple\python\pythonw.exe")
    assert "-Weekly -DaysOfWeek Monday,Friday -At '09:00'" in script
    assert "'C:\\Program Files\\Tri''ple\\python\\pythonw.exe'" in script  # quotes doubled, no injection
    assert "-I -m triple scheduled 7" in script and "Register-ScheduledTask" in script and "\\Triple\\" in script
    once = register_script(8, {"kind": "once", "at": "2026-12-24 15:00"}, python="pythonw.exe")
    assert "-Once -At '2026-12-24T15:00'" in once
    assert "Unregister-ScheduledTask" in unregister_script(7) and "'Triple 7'" in unregister_script(7)


def test_bad_values_never_reach_powershell():
    with pytest.raises(ValueError):
        register_script(1, {"kind": "daily", "time": "09:00'; Remove-Item C:\\ -Recurse; '"}, python="p.exe")
    with pytest.raises(ValueError):
        register_script(1, {"kind": "weekly", "days": ["MON; evil"], "time": "09:00"}, python="p.exe")


# running one at its time ----------------------------------------------------------------------------
from triple.claude_session import TextDelta, TurnEnd  # noqa: E402
from triple.schedule import run_scheduled  # noqa: E402


class FakeSession:
    def __init__(self, reply):
        self.reply, self.sent, self.closed = reply, [], False

    def send(self, text):
        self.sent.append(text)
        yield TextDelta(self.reply)
        yield TurnEnd(ok=True)

    def close(self):
        self.closed = True


def test_a_scheduled_run_gives_the_task_to_claude_and_records_the_result(tmp_path):
    store = Schedules(tmp_path / "s.json")
    sid = store.add("매일 9시", "받은 메일 정리해줘", live=True, now=NOW)
    made, said = {}, []

    def factory(item, work):
        made["item"], made["work"] = item, work
        made["session"] = FakeSession("메일 12개를 정리했어요.")
        return made["session"]

    result = run_scheduled(sid, store=store, session_factory=factory, notify=said.append, home=tmp_path)
    assert made["session"].sent == ["받은 메일 정리해줘"] and made["session"].closed
    assert made["item"]["live"] is True
    assert result == "메일 12개를 정리했어요." and "메일 12개" in said[0]
    from triple.memory import Memory

    assert Memory().tasks("받은 메일")[-1]["result"] == "메일 12개를 정리했어요."


def test_a_removed_schedule_does_nothing(tmp_path):
    said = []
    assert run_scheduled(42, store=Schedules(tmp_path / "s.json"), session_factory=lambda i, w: None,
                         notify=said.append, home=tmp_path) is None
    assert said == []


def test_a_billing_risk_stops_the_run(tmp_path):
    store = Schedules(tmp_path / "s.json")
    sid = store.add("매일 9시", "메일 정리", now=NOW)
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text('{"apiKeyHelper": "x"}', encoding="utf-8")
    said = []
    assert run_scheduled(sid, store=store, session_factory=lambda i, w: FakeSession("x"), notify=said.append,
                         home=tmp_path) is None
    assert "API" in said[0]
