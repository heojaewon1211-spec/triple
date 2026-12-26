"""2.8.0: what this PC answers itself (triple/answers.py)."""
import datetime as dt

import pytest
from test_app import make  # noqa: F401
from test_fast_paths import desk  # noqa: F401

from triple.answers import answer
from triple.reflex import Reflex

NOW = dt.datetime(2026, 12, 27, 10, 20)


@pytest.mark.parametrize("said, told", [
    ("32000 곱하기 3은?", "96,000이에요."), ("32,000 x 3", "96,000이에요."), ("15% 할인하면 얼마야 32000원", "27,200원이에요."), ("32000원에서 15% 할인하면 얼마야?", "27,200원이에요."), ("3만 5천원의 20%는?", "7,000원이에요."),
    ("(3+4)*2 =", "14예요."), ("12 더하기 7 빼기 3", "16이에요."), ("2 더하기 3 곱하기 4", "14예요."), ("100 나누기 3", "약 33.3333이에요."), ("1억 2천만원 나누기 12", "10,000,000이에요."), ("3만원 더하기 1만 5천원은 얼마야", "45,000원이에요."),
    ("3월 1일 무슨 요일이야", "3월 1일 일요일이에요."), ("이번 주 금요일 며칠이야", "12월 25일 금요일이에요."), ("다음 주 월요일이 며칠이야?", "12월 28일 월요일이에요."), ("1월 3일까지 며칠 남았어?", "7일 남았어요. 2027년 1월 3일 일요일이에요."),
    ("100일 뒤가 며칠이야", "2027년 4월 6일 화요일이에요."), ("지금 몇 시야", "오전 10시 20분이에요."),
    ("100에서 37 빼면?", "63이에요."), ("500에 20 더하면?", "520이에요."), ("12000원짜리 3개면 얼마야", "36,000원이에요."), ("12명이서 45만원 나누면 얼마야", "37,500원이에요."), ("5만원 3명이서 나누면?", "약 16,667원이에요."), ("2의 10제곱은", "1,024예요."),
    ("30평은 몇 제곱미터야?", "약 99.17제곱미터예요."), ("5피트 7인치 몇 센치야", "170.18센치예요."), ("2시간 30분은 몇 분이야", "150분이에요."), ("섭씨 30도는 화씨로 몇 도야", "화씨 86도예요."), ("60마일은 몇 킬로미터야", "약 96.56킬로미터예요."),
    ("내일 무슨 요일이야", "12월 28일 월요일이에요."), ("어제 며칠이었지", "12월 26일 토요일이에요."), ("이번 달 며칠 남았어", "4일 남았어요.")])
def test_told_here(said, told):
    assert answer(said, NOW) == told


@pytest.mark.parametrize("said", ["10 나누기 0", "010-1234-5678", "2026-12-27", "2월 30일 무슨 요일이야", "3번 눌러줘", "보고서 3장 요약해줘", "아이폰 15 얼마야", "코로나19 뭐야", "1+1 행사 뭐야", "100달러 얼마야", "50% 확대해줘", "24/7 뭐야", "9/11 뭐야",
                                  "3시간 20분 더하기 2시간", "9" * 30 + " 곱하기 " + "9" * 25, "배터리 오래 가는 노트북 추천해줘", "엑셀에서 3 더하기 4 입력해줘", "회의까지 며칠 남았어", "3시간은 며칠이야", "3분은 몇 개야", "2분기 매출 몇 개야", "10초에 몇 번 눌러야 해", "3미터는 몇 킬로그램이야", "10명 초대해줘"])
def test_what_is_claudes(said):
    assert answer(said, NOW) == ""


def test_what_was_done(monkeypatch):
    import triple.memory as memory

    assert answer("오늘 뭐 했지?", NOW) == "오늘 한 일은 아직 없어요."
    m = memory.Memory()
    for at, what in (("2026-12-26 15:00", "메일 정리해줘"), ("2026-12-27 09:10", "보고서 열어줘"), ("2026-12-27 10:00", "회의록 써줘")):
        monkeypatch.setattr("triple.memory.time.strftime", lambda f, at=at: at)
        m.note_task(what)
    assert answer("오늘 한 일 알려줘", NOW) == "오늘 한 일이에요.\n- 09:10 보고서 열어줘\n- 10:00 회의록 써줘"
    assert "메일 정리해줘" in answer("어제 뭐 했더라?", NOW) and "보고서" not in answer("어제 뭐 시켰지", NOW) and answer("오늘 뭐 할까", NOW) == ""


def test_in_the_chat_no_claude_is_started(make):  # noqa: F811
    a = make()
    a.send("12 곱하기 12는?")
    for _ in range(100):
        if not a._running:
            break
        __import__("time").sleep(0.02)
    assert a._chats.get(a._current)["messages"][-1]["parts"] == [{"text": "144예요."}]


def test_what_is_marked_is_copied(desk):  # noqa: F811
    t, _, _, _ = desk()
    keys, marked = [], ["안녕"]
    t.uia.selected_text = lambda: marked[0]
    r = Reflex(t, (0, 0))
    r._key = lambda key, times: keys.append(key) or "OK"
    assert r("이거 복사해줘") == "선택한 것 복사" and keys == ["ctrl+c"]
    marked[0] = ""
    assert r("이거 복사해줘") is None and keys == ["ctrl+c"]
