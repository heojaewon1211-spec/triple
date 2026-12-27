"""2.8.1: the card says who gets it and what it says, what was sent is remembered, and a scheduled task is told on the phone."""

import datetime as dt
from types import SimpleNamespace

import pytest
from test_fast_paths import desk  # noqa: F401 - fixture

from triple import phoneline, schedule
from triple.android import PhoneError
from triple.answers import answer
from triple.deeds import Deeds, asked, in_words, told
from triple.goes import goes_with, same
from triple.uia import Element


def F(name, y, state="", kind="Edit", x=100, wide=400, high=24, **kw):
    return Element(name, kind, (x, y, x + wide, y + high), state=state, **kw)


SEND = (100, 600, 180, 630)
LONG = "안녕하세요. 지난번에 말씀하신 자료를 정리해서 보내 드립니다. 보시고 궁금한 점이 있으면 언제든지 편하게 연락 주세요. 고맙습니다."


# who gets it, and what it says ----------------------------------------------------------------------------
@pytest.mark.parametrize("name, things, title, want", [
    ("a mail on a page, the address already taken as a chip", [F("검색", 10, "영수증"), F("보낸사람", 70, kind="Text"), F("me@home.kr", 70, kind="Text", x=200), F("수신자", 100, kind="ComboBox"),
     F("김민수 (minsu@example.com)", 100, kind="ListItem", x=180), F("제목", 130, "견적서"), F("메일 본문", 160, "내일 뵙겠습니다", high=400)], "메일 - Chrome",
     [("받는 사람", "김민수 (minsu@example.com)"), ("제목", "견적서"), ("내용", "“내일 뵙겠습니다”")]),
    ("typed, not yet taken, with a copy", [F("To", 100, "a@example.com; b@example.com"), F("Cc", 130, "boss@example.com"), F("Subject", 160, "Plan"), F("Message body", 190, "See you", high=300)], "Untitled - Message",
     [("받는 사람", "a@example.com; b@example.com"), ("참조", "boss@example.com"), ("제목", "Plan"), ("내용", "“See you”")]),
    ("chips that take several lines", [F("받는사람", 100, kind="Text", wide=60), *(F(f"p{i}@example.com", 100 + 30 * (i // 2), kind="Button", x=180 + 200 * (i % 2), wide=150) for i in range(5)),
     F("받는사람", 160, x=400), F("제목", 200, "공지"), F("본문", 240, "회의 있어요", high=200)], "메일", [("받는 사람", "p0@example.com, p1@example.com, p2@example.com 외 2명"), ("제목", "공지"), ("내용", "“회의 있어요”")]),
    ("a chat program: the window is called like the person", [F("", 500, "저녁에 봐", high=80)], "김민수", [("창", "김민수"), ("내용", "“저녁에 봐”")]),
    ("a chat on a page: the field says who reads it", [F("민수에게 메시지 보내기", 560, "저녁에 봐")], "Slack", [("받는 곳", "민수"), ("내용", "“저녁에 봐”")]),
    ("the same in English", [F("Message @minsu", 560, "hi")], "Discord", [("받는 곳", "@minsu"), ("내용", "“hi”")]),
    ("a form", [F("이름", 100, "홍길동"), F("연락처", 140, "010-1234-5678"), F("주소", 180, "서울시 중구"), F("메모", 220, "문 앞"), F("비밀번호", 260, "abcd1234!")], "신청서",
     [("이름", "홍길동"), ("연락처", "010-1234-5678"), ("주소", "서울시 중구"), ("그 밖에", "1칸 더")]),
    ("the name behind the label", [F("받는사람: 김민수", 100, kind="Button"), F("제목", 130, "견적"), F("메일 본문", 160, "안녕", high=300)], "Gmail", [("받는 사람", "김민수"), ("제목", "견적"), ("내용", "“안녕”")]),
    ("a letter that is a document", [F("받는 사람", 80, "이영희"), F("제목", 140, "보고"), F("보고 - 메시지", 170, "", "Document")], "보고", [("받는 사람", "이영희"), ("제목", "보고")]),
    ("several people in a chat", [F("민수, 영희 및 2명에게 새 메시지 입력", 560, "회의 시작")], "Teams", [("받는 곳", "민수, 영희 및 2명"), ("내용", "“회의 시작”")]),
    ("the talk is chosen in a list", [F("민수 저녁에 시간 돼?", 100, "chosen", "ListItem"), F("영희 네", 140, "", "ListItem"), F("메시지 입력", 560, "곧 도착해")], "WhatsApp",
     [("창", "WhatsApp"), ("고른 것", "민수 저녁에 시간 돼?"), ("내용", "“곧 도착해”")]),
    ("nothing but a window", [F("보내기", 600, kind="Button")], "제출 확인", [("창", "제출 확인")]),
])
def test_a_card_that_says_what_goes_out(name, things, title, want):
    assert goes_with("보내기", things, SEND, "보내기", title) == want


def test_of_two_letters_the_one_the_button_belongs_to():
    left = [F("받는사람", 100, "a@example.com", x=0, wide=300), F("제목", 130, "하나", x=0, wide=300), F("본문", 160, "왼쪽 글", x=0, wide=300, high=400)]
    right = [F("받는사람", 100, "b@example.com", x=900, wide=300), F("제목", 130, "둘", x=900, wide=300), F("본문", 160, "오른쪽 글", x=900, wide=300, high=400)]
    assert dict(goes_with("보내기", left + right, (900, 600, 980, 630)))["받는 사람"] == "b@example.com"
    assert dict(goes_with("보내기", left + right, (0, 600, 80, 630))) == {"받는 사람": "a@example.com", "제목": "하나", "내용": "“왼쪽 글”"}


def test_a_long_letter_a_secret_and_a_field_that_does_not_say():
    assert goes_with("보내기", [F("본문", 100, LONG)], SEND)[-1][1].endswith(f"…” ({len(LONG)}자)")
    assert goes_with("보내기", [F("본문", 100, "비밀번호는 abcd1234 예요")], SEND)[-1] == ("내용", "(가려 둔 글)")
    assert goes_with("보내기", [F("본문", 100)], SEND, read=lambda e: "읽어 온 글")[-1] == ("내용", "“읽어 온 글”")
    assert goes_with("보내기", [F("", 100)], SEND, title="민수", says="곧 쓸 글") == [("창", "민수"), ("내용", "“곧 쓸 글”")]
    assert goes_with("보내기", [F("본문", 100, "숨은 글", hidden=True)], SEND) == []


@pytest.mark.parametrize("lines, button, want", [
    ([("상품 금액", "30,000원"), ("배송비", "3,000원"), ("총 결제금액", "33,000원")], "결제하기", "총 결제금액 33,000원"),
    ([("Subtotal", "$20.00"), ("Shipping", "$5.00"), ("Order total", "$25.00"), ("You save", "$3.00")], "Place your order", "Order total $25.00"),
    ([("프리미엄", "월 9,900원"), ("언제든 해지할 수 있어요", "")], "구독하기", "프리미엄 월 9,900원"),
    ([("합계", "12,000원"), ("5만원 이상 무료배송", "")], "주문하기", "합계 12,000원"),
    ([("보낼 금액", "50,000원"), ("잔액", "1,200,000원")], "송금하기", "보낼 금액 50,000원"), ([("잔액", "1,200,000원")], "결제하기", None),
    ([("총 상품금액", "45,000원"), ("최종 결제 금액", "40,000원"), ("적립 예정", "400원")], "결제하기", "최종 결제 금액 40,000원"),
    ([("Total due today", "$0.00"), ("Then", "$9.99/month")], "Start free trial", "Total due today $0.00"), ([("Gesamtsumme", "25,99 €")], "Pay now", "Gesamtsumme 25,99 €"),
    ([("合計", "1,200円")], "支払う", "合計 1,200円"), ([("총 결제금액33,000원", "")], "결제하기", "총 결제금액 33,000원"), ([("총 33,000원", "")], "33,000원 결제하기", None), ([("주문 상품", "3개")], "결제하기", None)])
def test_how_much(lines, button, want):
    things = [e for i, (a, b) in enumerate(lines) for e in (F(a, 100 + 30 * i, kind="Text", wide=120), F(b, 100 + 30 * i, kind="Text", x=300, wide=100))]
    got = goes_with("결제", things, SEND, button)
    assert (got[0][1] if got else None) == want


def test_who_gets_the_money():
    things = [F(w, 100 + 30 * i, kind="Text", x=x, wide=180) for i, r in enumerate((("받는 분", "김민수"), ("보낼 금액", "50,000원"), ("잔액", "1,200,000원"))) for x, w in zip((100, 300), r)]
    assert goes_with("송금", things, SEND, "송금하기") == [("받는 사람", "김민수"), ("화면의 금액", "보낼 금액 50,000원")]


def test_what_is_deleted():
    rows = [F(f"{n}.txt", 100 + 20 * i, "chosen" if n != "d" else "", "ListItem") for i, n in enumerate("abcde")]
    assert goes_with("삭제", rows, SEND) == [("고른 것", "a.txt, b.txt, c.txt 외 1개")]
    assert goes_with("삭제", [F("광고 메일", 100, "on", "CheckBox"), F("중요 메일", 130, "off", "CheckBox")], SEND) == [("체크한 것", "광고 메일")]
    assert goes_with("설치", rows, SEND) == []
    for foot, n in (("3개 항목 선택함 12KB", 3), ("3 items selected", 3), ("12개 선택됨", 12), ("1,024개의 파일을 선택했어요", 1024), ("50 selected", 50)):
        assert goes_with("삭제", [F(foot, 700, kind="Text")], SEND) == [("고른 수", f"{n}개")], foot
    assert goes_with("삭제", [*rows, F("4개 항목 선택함", 700, kind="Text")], SEND) == [("고른 것", "a.txt, b.txt, c.txt 외 1개")]
    assert goes_with("삭제", [F("5개 항목", 700, kind="Text"), F("하나를 선택하세요", 720, kind="Text")], SEND) == []


def test_still_the_same():
    was = [("받는 사람", "a@x.kr"), ("내용", "“안녕”")]
    assert same(was, was) and not same(was, was[1:]) and same(was, was[:1]) and same([("창", "(3) 메일")], [("창", "(4) 메일")])
    assert same([("창", "대화"), ("내용", "“응”")], [("창", "민수님이 메시지를 보냈어요!"), ("내용", "“응”")], page=True) and not same([("창", "민수"), ("내용", "“응”")], [("창", "영희"), ("내용", "“응”")])
    assert same([("창", "x"), ("고른 것", "민수 저녁에 봐 오후 3:10")], [("창", "x"), ("고른 것", "민수 어디야? 방금")]) and not same([("창", "x"), ("고른 것", "민수 네")], [("창", "x"), ("고른 것", "영희 네")])
    assert same([("화면의 금액", "오늘 03:12:11 남음 33,000원")], [("화면의 금액", "오늘 03:12:09 남음 33,000원")]) and not same([("화면의 금액", "총 33,000원")], [("화면의 금액", "총 330,000원")])
    assert not same([("고른 것", "a.txt")], [("고른 것", "a.txt, b.txt")])
    assert not same(was, [("받는 사람", "b@x.kr"), ("내용", "“안녕”")]) and not same(was[1:], was) and not same(was, [*was, ("참조", "c@x.kr")])


# on the PC --------------------------------------------------------------------------------------------------
def mail(to="minsu@example.com", body="내일 뵙겠습니다"):
    return [F("받는사람", 100, to), F("제목", 130, "견적서"), F("본문", 160, body, high=300), Element("보내기", "Button", SEND)]


def test_the_card_and_the_record(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    assert t.press_element("보내기").startswith("pressed")
    card = ov.confirms[0][0]
    assert "받는 사람: minsu@example.com" in card and "제목: 견적서" in card and "내용: “내일 뵙겠습니다”" in card
    row, = Deeds().all()
    assert row["what"] == "보내기" and in_words(row) == "minsu@example.com에게 제목 견적서, “내일 뵙겠습니다” (app)"
    said = answer("오늘 뭐 보냈어?")
    assert "보낸 건 1개" in said and "minsu@example.com에게" in said and "minsu@example.com" in told(1)


def test_what_was_not_pressed_is_not_in_the_record(desk):  # noqa: F811
    t, _, _, ov = desk(*mail(), approve=False)
    assert t.press_element("보내기").startswith("The user declined") and len(ov.confirms) == 1
    assert Deeds().all() == [] and "보낸 건 기록에 없어요" in answer("오늘 뭐 보냈어?")


def test_it_was_changed_while_the_user_was_asked(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    say_yes = ov.confirm

    def slowly(*a, **k):
        uia.elements[0] = F("받는사람", 100, "someone@else.example")
        return say_yes(*a, **k)

    ov.confirm = slowly
    assert "changed while the user was asked" in t.press_element("보내기")
    assert uia.invoked == [] and Deeds().all() == []


def test_several_steps_and_no_questions(desk):  # noqa: F811
    t, _, _, ov = desk(*mail(), confirm_final_presses=False)
    said = t.do_steps([{"action": "press_element", "text": "보내기"}, {"action": "press_element", "text": "없는 버튼"}])
    assert "1. press_element: pressed" in said and not ov.confirms
    assert [r["what"] for r in Deeds().all()] == ["보내기"], "it was sent, whatever came after it"


def test_nothing_chosen_is_not_made_up_and_costs_one_look(desk):  # noqa: F811
    t, uia, _, ov = desk(F("a.txt", 100, "", "ListItem"), Element("삭제", "Button", SEND))
    looks, real = [], uia.elements_in_foreground

    def look(*a, **k):
        looks.extend([1] if k.get("states") else [])
        return real(*a, **{x: y for x, y in k.items() if x not in ("states", "budget_s")})

    uia.elements_in_foreground = look
    assert t._goes("삭제", "삭제", None) == [] and len(looks) == 1
    assert t.press_element("삭제").startswith("pressed") and "고른 것" not in ov.confirms[0][0]


def test_a_window_that_cannot_be_read_still_asks(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    t._goes = lambda *a, **k: []
    assert t.press_element("보내기").startswith("pressed") and "보내기" in ov.confirms[0][0]


# asking about it --------------------------------------------------------------------------------------------
NOW = dt.datetime(2026, 12, 27, 15, 0)  # a Sunday


@pytest.fixture
def deeds(tmp_path):
    d = Deeds(tmp_path / "deeds.jsonl")
    for days, hour, what, goes in ((0, 9, "보내기", [("받는 곳", "민수"), ("내용", "“네”")]), (0, 14, "보내기", [("창", "가족방"), ("내용", "“저녁 먹고 가요”")]), (1, 10, "결제", [("화면의 금액", "총 결제금액 33,000원")]),
                                   (6, 10, "삭제", [("고른 것", "a.txt")]), (100, 10, "삭제", [("고른 것", "옛날.txt")])):
        d.add(what, "버튼", "app.exe", goes, NOW.replace(hour=hour) - dt.timedelta(days=days))
    return d


@pytest.mark.parametrize("said, holds", [
    ("오늘 뭐 보냈어?", ["2개", "09:00 민수에게 “네” (app)", "14:00 가족방 “저녁 먹고 가요”"]), ("어제 결제한 거 알려줘", ["1개", "총 결제금액 33,000원"]), ("이번 주에 지운 거 뭐야", ["1개", "12월 21일", "a.txt"]),
    ("방금 뭐 보냈어", ["방금 제가 보낸 건 기록에 없어요"]), ("지난주에 뭐 결제했어?", ["없어요"]), ("12월 26일에 뭐 샀어", ["33,000원"]), ("오늘 누구한테 메일 보냈어", ["민수에게"]), ("최근에 뭐 올렸어", ["2개"]),
    ("오늘 뭐 보냈는지 알려줘", ["2개"]), ("오늘 민수한테 뭐라고 보냈어?", ["1개", "“네”"]), ("오늘 보낸 메시지 뭐야", ["2개"]), ("9월 18일에 뭐 지웠어", ["90일 동안만", "이제 알 수 없어요"]), ("10월 1일에 뭐 지웠어", ["기록에 없어요"]), ("이번 주에 삭제한 파일 알려줘", ["a.txt"])])
def test_what_did_you_send(deeds, said, holds):
    got = asked(said, NOW, deeds, [])
    assert all(h in got for h in holds), got


def test_what_did_you_do(deeds):
    got = asked("너 오늘 뭐 했어?", NOW, deeds, [{"at": "2026-12-27 08:30", "request": "메일 정리해줘", "result": ""}, {"at": "2026-12-26 08:30", "request": "어제 일", "result": ""}])
    assert "한 일은 1개" in got and "08:30 메일 정리해줘" in got and "어제 일" not in got and "되돌릴 수 없는 건 2개" in got


@pytest.mark.parametrize("said", ["민수가 오늘 뭐 보냈어?", "방금 보낸 거 취소해줘", "어제 보낸 메일 찾아줘", "오늘 뭐 했어?", "오늘 뭐 보낼까", "오늘 온 메일 알려줘", "오늘 산 정상 날씨", "어제 지운 파일 되살려줘",
                                  "오늘 메일 보내줘", "오늘 할 일 알려줘", "오늘 결제할 거 있어?", "어제 산 책 읽어줘", "13월 40일에 뭐 샀어 말고",
                                  "오늘 영희한테 뭐 보냈어", "어제 보낸 메일 뭐야", "오늘 영희한테 보낸 거 있어?"])
def test_not_a_question_about_it(deeds, said):
    assert asked(said, NOW, deeds, []) == ""


def test_the_record_keeps_no_secret_and_not_for_ever(tmp_path, monkeypatch):
    d = Deeds(tmp_path / "d.jsonl")
    d.add("보내기", "보내기", goes=[("내용", "비밀번호는 abcd1234 예요")])
    assert "abcd1234" not in d.path.read_text(encoding="utf-8")
    d.path.write_text(d.path.read_text(encoding="utf-8") + "broken\n[]\n", encoding="utf-8")
    assert len(d.all()) == 1
    monkeypatch.setattr("triple.deeds.TRIM_AT", 10)
    monkeypatch.setattr("triple.deeds.KEEP", 3)
    for i in range(6):
        d.add("삭제", str(i))
    assert [r["button"] for r in d.all()] == ["3", "4", "5"]
    d.clear()
    assert d.all() == []


# on the phone -----------------------------------------------------------------------------------------------
class There:
    """A phone that may be away."""
    here, heard = True, []

    def __init__(self, row, phones):
        self.row = row

    def ask(self, do, seconds, **what):
        if not There.here:
            raise PhoneError("away")
        There.heard.append((self.row["phone"], do, what["text"]))
        return {"ok": True}

    def close(self):
        pass


@pytest.fixture
def phone(monkeypatch):
    There.here, There.heard = True, []
    monkeypatch.setattr(schedule, "_toast", lambda text: None)
    monkeypatch.setattr("triple.phone.send", lambda text: False)
    return SimpleNamespace(all=lambda: [{"phone": "p1", "token": "t"}])


def test_a_scheduled_task_is_told_on_the_phone(phone, monkeypatch):
    monkeypatch.setattr(phoneline, "Phones", lambda: phone)
    post = phoneline.post
    monkeypatch.setattr(phoneline, "post", lambda text: post(text, make=There))
    schedule.tell("메일 5개를 정리했어요")
    assert There.heard == [("p1", "tell", "메일 5개를 정리했어요")]
    from triple.nudges import Nudges

    Nudges().set("phone", False)
    schedule.tell("또 했어요")
    assert len(There.heard) == 1, "switched off on the page 비서"


def test_a_phone_that_was_away_hears_it_later_and_once(phone):
    There.here = False
    assert phoneline.post("하나", phone, There) == 0 and phoneline.post("둘", phone, There) == 0
    There.here = True
    assert phoneline.post("셋", phone, There) == 1
    assert [t for _, _, t in There.heard] == ["하나", "둘", "셋"] and phoneline.kept_for("p1") == []


def test_the_window_brings_it_when_the_phone_is_back(phone):
    There.here = False
    phoneline.post("예약한 일을 했어요", phone, There)
    assert phoneline.kept_for("p2") == []
    news, = phoneline.kept_for("p1")
    assert news["text"] == "예약한 일을 했어요" and news["news"] and phoneline.kept_for("p1") == []


def test_what_was_kept_too_long_is_no_news(phone, monkeypatch):
    phoneline.keep_for("p1", {"text": "옛 소식"})
    now = phoneline.time.time()
    monkeypatch.setattr(phoneline.time, "time", lambda: now + phoneline.NEWS_KEEPS + 1)
    assert phoneline.kept_for("p1") == []


# 2.8.1, looked at once more --------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Message Body", "Message here", "Message (optional)", "Message input", "Reply all", "여기에 메시지를 입력하세요", "아래에 댓글 입력", "이 대화에 메시지 보내기",
                                  "새 메시지에 답장", "채팅방에 메시지 입력", "받는 사람에게 메시지"])
def test_a_field_that_only_speaks_of_itself_names_nobody(name):
    rows = dict(goes_with("보내기", [F(name, 100, "안녕")], SEND, title="점심 모임"))
    assert "받는 곳" not in rows and rows["창"] == "점심 모임" and rows["내용"] == "“안녕”"


@pytest.mark.parametrize("name, whom", [("Message #general", "#general"), ("Reply to Kim", "Kim"), ("Message Bodhi", "Bodhi"), ("#일반에 메시지 보내기", "#일반"), ("김민수 님에게 메시지 보내기", "김민수"),
                                        ("모두에게 메시지 보내기", "모두"), ("위민수에게 메시지 보내기", "위민수")])
def test_a_field_that_names_somebody(name, whom):
    assert dict(goes_with("보내기", [F(name, 100, "안녕")], SEND))["받는 곳"] == whom


@pytest.mark.parametrize("told, many", [("3 of 100 selected", 3), ("3/100개 선택", 3), ("100개 중 3개 선택됨", 3), ("3건 선택", 3), ("5통 선택됨", 5), ("사진 4장 선택됨", 4), ("선택한 파일 3개", 3),
                                        ("선택됨 3개", 3), ("선택 항목 (3)", 3), ("Selected: 4", 4), ("4 out of 90 messages selected", 4), ("1,204개 선택됨", 1204), ("7 items selected", 7)])
def test_how_many_are_chosen(told, many):
    assert goes_with("삭제", [F(told, 100, "", "Text")], SEND) == [("고른 수", f"{many}개")]


@pytest.mark.parametrize("told", ["0개 선택", "선택하세요 (필수)", "3개월 전", "옵션 선택", "파일 3개"])
def test_nothing_is_counted_where_nothing_was_chosen(told):
    assert goes_with("삭제", [F(told, 100, "", "Text")], SEND) == []


def test_boxes_that_are_only_called_choose_stand_for_their_row():
    def table(box):
        return [e for i in range(4) for e in (Element(box, "CheckBox", (10, 100 + 40 * i, 30, 120 + 40 * i), state="on" if i in (1, 2) else "off"),
                                              Element(f"주문서 {i}.pdf", "Hyperlink", (50, 100 + 40 * i, 200, 120 + 40 * i)), Element("12월 3일", "Text", (400, 100 + 40 * i, 460, 120 + 40 * i)))]

    for box in ("", "선택", "이 항목 선택", "Select item 3", "Select row"):
        assert goes_with("삭제", table(box), SEND) == [("체크한 것", "주문서 1.pdf, 주문서 2.pdf")], box
    assert goes_with("삭제", table("광고 받기"), SEND) == [("체크한 것", "광고 받기")]


def test_what_was_agreed_to_and_is_gone_is_not_done(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    ask = ov.confirm

    def gone(*a, **k):
        uia.elements[:] = [e for e in uia.elements if e.kind == "Button"]
        return ask(*a, **k)

    ov.confirm = gone
    assert "changed while the user was asked" in t.press_element("보내기") and uia.invoked == []


@pytest.mark.parametrize("line, two", [("받는 사람: 민수", ("받는 사람", "민수")), ("내용: “10:30에 봐요”", ("내용", "“10:30에 봐요”")), ("이미 한 번 했어요. 두 번 하게 될 수 있어요", ("", "이미 한 번 했어요. 두 번 하게 될 수 있어요")),
                                       ("창에 적힌 말이 아주 길어요: 네", ("", "창에 적힌 말이 아주 길어요: 네")), ("제목: ", ("", "제목: "))])
def test_the_card_has_two_columns(line, two):
    from triple.overlay import _label_and_words

    assert _label_and_words(line) == two
