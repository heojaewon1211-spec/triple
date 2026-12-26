"""2.8.0: timers, alarms and reminders at once, without Claude (triple/reminders.py)."""
import datetime as dt
from xml.dom.minidom import parseString

import pytest
from test_app import make  # noqa: F401
from test_care import made  # noqa: F401

from triple.reminders import Reminders, set_by_words, understand
from triple.toast import alarm_xml

NOW = dt.datetime(2026, 12, 27, 10, 20, 30)  # a Sunday


class Ring:
    def __init__(self, works=True):
        self.set_, self.works = [], works

    def set(self, key, at, text, loud):
        self.set_.append((key, at, text, loud))
        return self.works

    def take_away(self, key):
        self.set_ = [s for s in self.set_ if s[0] != key]


@pytest.mark.parametrize("said, at, text", [
    ("10분 타이머 맞춰줘", "12-27 10:30:30", "10분 지났어요!"), ("라면 타이머 3분 30초", "12-27 10:24:00", "라면 3분 30초 지났어요!"), ("한 시간 반 타이머", "12-27 11:50:30", "1시간 30분 지났어요!"),
    ("5분 뒤에 알려줘", "12-27 10:25:30", "말씀하신 시간이에요."), ("30분 있다가 빨래 꺼내라고 알려줘", "12-27 10:50:30", "빨래 꺼내세요."), ("3시에 약 먹으라고 알려줘", "12-27 15:00:00", "약 먹으세요."),
    ("세 시 반에 회의 있다고 알려줘", "12-27 15:30:00", "회의 있다고 알려 달라고 하셨어요."), ("9시에 알려줘", "12-27 21:00:00", "말씀하신 시간이에요."), ("내일 9시에 회의 있다고 알려줘", "12-28 09:00:00", "회의 있다고 알려 달라고 하셨어요."),
    ("내일 3시에 쿠키 만들라고 알려줘", "12-28 15:00:00", "쿠키 만드세요."), ("내일 아침 7시에 나 깨워줘", "12-28 07:00:00", "일어날 시간이에요!"), ("다음 주 월요일 오후 2시에 치과 간다고 알려줘", "12-28 14:00:00", "치과 간다고 알려 달라고 하셨어요."),
    ("회의 있다고 11시 10분에 알려줘", "12-27 11:10:00", "회의 있다고 알려 달라고 하셨어요.")])
def test_what_is_understood(said, at, text):
    got = understand(said, NOW)
    assert (got["do"], got["at"].strftime("%m-%d %H:%M:%S"), got["text"]) == ("add", at, text)


@pytest.mark.parametrize("said", ["내일 9시에 날씨 알려줘", "5분 뒤에 결과 알려줘", "회의 10분 전에 알려줘", "다운로드 끝나면 알려줘", "이메일 알려줘", "3시에 뭐 하라고 했는지 알려줘", "내일 비 오면 알려줘", "알림 꺼줘", "10분 뒤에 유튜브 열어줘",
                                  "3시에 메일 보내줘", "지금 몇 시야", "타이머 앱 열어줘", "3시에 회의 있어?", "어제 3시에 왔다고 알려줘", "25시에 약 먹으라고 알려줘"])
def test_what_is_claudes(said):
    assert understand(said, NOW) is None


@pytest.mark.parametrize("hour, said, at", [(22, "7시에 깨워줘", "12-28 07:00"), (22, "11시에 알려줘", "12-27 23:00"), (23, "12시에 알려줘", "12-28 00:00"), (9, "12시에 알려줘", "12-27 12:00"), (1, "3시에 약 먹으라고 알려줘", "12-27 15:00"), (16, "3시에 약 먹으라고 알려줘", "12-28 15:00")])
def test_the_next_such_hour_somebody_is_awake_at(hour, said, at):
    assert understand(said, NOW.replace(hour=hour, minute=30))["at"].strftime("%m-%d %H:%M") == at


def test_set_told_and_taken_away():
    its, ring = Reminders(Ring()), None
    ring = its.ring
    assert its.do(understand("라면 타이머 3분 맞춰줘", NOW), NOW) == "라면 타이머 3분 시작했어요."
    assert its.do(understand("3시에 약 먹으라고 알려줘", NOW), NOW) == "오늘 오후 3시에 알려 드릴게요."
    assert its.do(understand("30분 뒤에 알려줘", NOW), NOW) == "30분 뒤(오전 10시 50분)에 알려 드릴게요."
    assert [s[3] for s in ring.set_] == [True, False, False]  # a timer rings until it is answered
    later = NOW + dt.timedelta(seconds=60)
    assert its.do(understand("타이머 얼마나 남았어?"), later) == "라면 타이머 2분 남음이에요."
    assert its.do(understand("맞춰둔 알림 뭐 있어?"), later).count(",") == 2
    assert its.do(understand("알림 취소해줘"), later).startswith("여러 개예요") and len(its.all()) == 3
    assert its.do(understand("3시 알림 취소해줘"), later) == "취소했어요: 오늘 오후 3시: 약 먹으라고"
    assert its.do(understand("타이머 꺼줘"), later).startswith("취소했어요: 라면") and len(ring.set_) == 1
    assert its.do(understand("알림 다 지워줘"), later).startswith("취소했어요") and its.all() == [] and ring.set_ == []


def test_one_that_comes_again():
    its = Reminders(Ring())
    assert its.do(understand("평일 아침 7시에 깨워줘", NOW), NOW) == "평일 07:00에 깨워 드릴게요."
    assert [s[1].strftime("%m-%d") for s in its.ring.set_] == ["12-28", "12-29", "12-30", "12-31", "01-01"]  # Windows has a week of them
    assert its.due(NOW) == []
    assert [r["text"] for r in its.due(dt.datetime(2026, 12, 28, 7, 0, 1))] == ["일어날 시간이에요!"]
    assert its.all()[0]["at"] == "2026-12-29 07:00:00" and [s[1].strftime("%m-%d") for s in its.ring.set_][0] == "12-29"


def test_the_notification_is_well_made():
    seen = parseString(alarm_xml("자비스 & 나", "약 <먹으세요>\x01", True))
    assert seen.documentElement.getAttribute("scenario") == "alarm" and "snooze" in seen.toxml() and "Looping" in seen.toxml()
    assert "Looping" not in alarm_xml("a", "b", False)


def test_for_claude():
    its = Reminders(Ring())
    assert set_by_words(its, "내일 오후 3시", "회의가 있어요.", NOW).startswith("set: 내일 오후 3시") and set_by_words(its, "30분 뒤", "빨래", NOW).startswith("set: 오늘")
    for when, text in (("언젠가", "x"), ("어제 3시", "x"), ("내일 9시", "")):
        with pytest.raises(ValueError):
            set_by_words(its, when, text, NOW)


def test_told_at_its_time_even_when_turned_off(made):  # noqa: F811
    c = made.care
    c.nudges.set("on", False)
    c.reminders.ring = Ring()
    c.reminders.add(NOW, "약 먹으세요.")
    c.ring(NOW - dt.timedelta(seconds=5))
    assert made.app.events == []
    c.ring(NOW + dt.timedelta(seconds=1))
    assert "약 먹으세요." in str(made.app.events) and made.toasts == [] and c.reminders.all() == []
    c.reminders.ring = Ring(works=False)
    c.reminders.add(NOW, "물 마시세요.")
    c.ring(NOW + dt.timedelta(hours=3))
    assert "12/27 10:20에 알려 달라고 하신 것: 물 마시세요." in str(made.toasts)


def test_in_the_chat_without_claude(make):  # noqa: F811
    a = make()
    a._care.reminders.ring = Ring()
    assert a._reminder("10분 타이머 맞춰줘") == "타이머 10분 시작했어요." and a._reminder("크롬 열어줘") == "" and a._reminder("폰에서 10분 타이머 맞춰줘") == ""
    rows = a.reminders()
    assert rows[0]["when"].startswith("타이머") and a.drop_reminder(rows[0]["id"]) == []
