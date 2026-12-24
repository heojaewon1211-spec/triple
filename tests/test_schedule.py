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
    # 0.3.3: these were quietly taken for another time
    ("매달 1일 9시", {"kind": "monthly", "day": 1, "time": "09:00"}),
    ("매월 말일 18:00", {"kind": "monthly", "day": 31, "time": "18:00"}),
    ("월수금 9시", {"kind": "weekly", "days": ["MON", "WED", "FRI"], "time": "09:00"}),
    ("매주 화목 오후 2시", {"kind": "weekly", "days": ["TUE", "THU"], "time": "14:00"}),
    ("월요일부터 금요일까지 9시", {"kind": "weekly", "days": ["MON", "TUE", "WED", "THU", "FRI"], "time": "09:00"}),
    ("monday 9am", {"kind": "weekly", "days": ["MON"], "time": "09:00"}),
    ("다음 주 월요일 9시", {"kind": "once", "at": "2026-12-28 09:00"}),
    ("이번 주 금요일 오후 3시", {"kind": "once", "at": "2026-12-25 15:00"}),
    ("다음 달 1일 9시", {"kind": "once", "at": "2027-01-01 09:00"}),
    ("3일 뒤 9시", {"kind": "once", "at": "2026-12-25 09:00"}),
    ("30분 뒤", {"kind": "once", "at": "2026-12-22 10:30"}),
    ("한 시간 반 뒤", {"kind": "once", "at": "2026-12-22 11:30"}),
    ("1시간마다", {"kind": "every", "minutes": 60}),
    ("한 시간마다", {"kind": "every", "minutes": 60}),
    ("밤 12시", {"kind": "daily", "time": "00:00"}),
    ("오늘 밤 12시", {"kind": "once", "at": "2026-12-23 00:00"}),
    ("오늘 밤 1시", {"kind": "once", "at": "2026-12-23 01:00"}),
    ("일요일 밤 12시", {"kind": "weekly", "days": ["MON"], "time": "00:00"}),
    ("낮 2시", {"kind": "daily", "time": "14:00"}),
    ("점심 1시", {"kind": "daily", "time": "13:00"}),
    ("정오", {"kind": "daily", "time": "12:00"}),
    ("오후 3:00", {"kind": "daily", "time": "15:00"}),
    ("아홉 시", {"kind": "daily", "time": "09:00"}),
    ("2월 29일 9시", {"kind": "once", "at": "2028-02-29 09:00"}),
])
def test_when(text, want):
    assert parse_when(text, now=NOW) == want


@pytest.mark.parametrize("text", [
    "언젠가", "매일", "25시", "오늘 9시",  # no time; bad hour; already past
    "내일 3시", "30분마다 9시부터", "평일 9시부터 6시", "매일 9시 5분 전", "매일 9시, 18시", "매년 1월 1일 9시",
    "격주 월요일 9시", "매주 9시", "2월 30일 9시", "1분마다", "매달 32일 9시", "다음 주 9시"])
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


# 0.3.3 ---------------------------------------------------------------------------------------------------
class Bad(FakeSession):
    def send(self, text):
        yield TurnEnd(ok=False, text="사용량 한도")


def run(store, sid, session, tmp_path, **kw):
    said, scripts = [], []
    out = run_scheduled(sid, store=store, session_factory=lambda i, w: session, notify=said.append, home=tmp_path,
                        runner=scripts.append, **kw)
    return out, said, scripts


def test_a_one_time_schedule_goes_when_done_and_stays_with_the_reason_when_not(tmp_path):
    from triple.schedule import status

    store = Schedules(tmp_path / "s.json")
    a = store.add("30분 뒤", "메일 정리")
    _, _, scripts = run(store, a, FakeSession("했어요"), tmp_path)
    assert store.get(a) is None and "Unregister" in scripts[0]
    b = store.add("30분 뒤", "메일 정리")
    out, said, _ = run(store, b, Bad(""), tmp_path)
    assert "사용량 한도" in out and "사용량 한도" in said[0] and "사용량 한도" in status(store.get(b))


def test_a_run_that_hangs_is_stopped(tmp_path):
    import threading

    class Stuck(FakeSession):
        gone = threading.Event()

        def send(self, text):
            assert self.gone.wait(10)
            yield TurnEnd(ok=False, text="stopped")

        def close(self):
            self.gone.set()

    store = Schedules(tmp_path / "s.json")
    out, _, _ = run(store, store.add("매일 9시", "메일 정리"), Stuck(""), tmp_path, limit_s=0.05)
    assert "멈췄어요" in out


def test_a_monthly_schedule_runs_once_a_month_even_when_the_pc_was_off_that_day(tmp_path):
    store = Schedules(tmp_path / "s.json")
    sid = store.add("매달 1일 9시", "월간 보고", now=NOW)
    ran = [str(day) for day in (dt.date(2026, 12, 23) + dt.timedelta(days=i) for i in range(75))
           if day != dt.date(2027, 1, 1)  # the PC was off
           and run(store, sid, FakeSession("했어요"), tmp_path, now=dt.datetime.combine(day, dt.time(9)))[0]]
    assert ran == ["2027-01-02", "2027-02-01", "2027-03-01"]


def test_the_scripts_for_the_new_kinds():
    every = register_script(1, {"kind": "every", "minutes": 60}, python="p.exe")
    assert "AddMinutes(60)" in every and "-RepetitionInterval (New-TimeSpan -Minutes 60)" in every
    assert "-Daily -At '09:00'" in register_script(1, {"kind": "monthly", "day": 1, "time": "09:00"}, python="p.exe")


def test_two_processes_adding_at_once_lose_nothing(tmp_path):
    import subprocess
    import sys

    code = ("import sys, pathlib; from triple.memory import Memory; m = Memory(pathlib.Path(sys.argv[1]));"
            "[m.remember(f'{sys.argv[2]} {i}') for i in range(25)]")
    path = tmp_path / "m.json"
    both = [subprocess.Popen([sys.executable, "-c", code, str(path), who]) for who in ("가", "나", "다")]
    assert [p.wait(60) for p in both] == [0, 0, 0]
    from triple.memory import Memory

    assert len(Memory(path).facts()) == 75


# a task the user kept runs without Claude (1.5.3) ------------------------------------------------------------
class _Hands:
    def __init__(self, done, known=True):
        self.done, self.known, self.closed = done, known, False

    def knows(self, text, goes_on):
        return self.known

    def do(self, text):
        if isinstance(self.done, Exception):
            raise self.done
        return self.done

    def close(self):
        self.closed = True


def _run(tmp_path, hands, live=True, home=None):
    store, told, session = Schedules(tmp_path / "s.json"), [], FakeSession("Claude가 했어요.")
    sid = store.add("매일 9시", "보고서 열어줘", live=live, now=NOW)
    result = run_scheduled(sid, store=store, session_factory=lambda i, w: session, notify=told.append,
                           home=home or tmp_path, hands_factory=lambda: hands)
    return result, told, session


def test_a_kept_task_on_a_schedule_needs_no_claude(tmp_path):
    hands = _Hands("배운 작업: 보고서 열어줘")
    result, told, session = _run(tmp_path, hands)
    assert result == hands.done and told == ["보고서 열어줘: 했어요."] and session.sent == [] and hands.closed


def test_claude_takes_over_what_could_not_be_done_at_once(tmp_path):
    from triple.reflex import Handoff

    assert _run(tmp_path, _Hands(Handoff("rest: step 2")))[2].sent == ["rest: step 2"]
    for hands, live in ((_Hands("x", known=False), True), (_Hands("x"), False)):
        result, _, session = _run(tmp_path, hands, live)
        assert session.sent == ["보고서 열어줘"] and result == "Claude가 했어요."
    assert "look at the screen first" in _run(tmp_path, _Hands(RuntimeError("x")))[2].sent[0]


def test_what_the_user_stopped_is_not_gone_on_with(tmp_path):
    result, told, session = _run(tmp_path, _Hands("메모장 열기: 멈췄어요"))
    assert session.sent == [] and told == ["보고서 열어줘: 멈췄어요."]
