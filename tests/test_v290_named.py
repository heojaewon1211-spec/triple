"""2.9.0: a yes holds for what the question named: who gets it, how much it is, what is chosen."""
import pytest
from test_fast_paths import E, desk  # noqa: F401

from triple.goes import covers

TO = lambda w: [("받는 사람", w), ("내용", "“안녕”")]  # noqa: E731


@pytest.mark.parametrize("said, goes, button", [
    ("김민수에게 메일을 보낼까요?", TO("김민수"), ""), ("민수에게 메일을 보낼까요?", TO("김민수"), ""), ("민수님께 보낼까요?", TO("김민수 팀장님"), ""),
    ("minsu@example.com으로 보낼까요?", TO("minsu@example.com"), ""), ("김민수에게 보낼까요?", TO("김민수 <minsu@example.com>"), ""), ("민수와 영희에게 보낼까요?", TO("김민수, 이영희"), ""),
    ("팀원 12명에게 보낼까요?", TO("김민수, 이영희, 박철수 외 9명"), ""), ("엄마에게 보낼까요?", TO("엄마❤️"), ""), ("Send it to John?", TO("John Smith"), ""),
    ("50,000원을 결제할까요?", [("화면의 금액", "총 결제 금액 50,000원")], ""), ("5만원 결제할까요?", [("화면의 금액", "총 50,000원")], ""), ("1만 2천원을 낼까요?", [("화면의 금액", "12,000원")], ""),
    ("$12.50를 낼까요?", [("화면의 금액", "Total $12.50")], ""), ("3만 5천원 결제할까요?", [], "35,000원 결제하기"), ("a.txt를 지울까요?", [("고른 것", "a.txt")], ""),
    ("파일 5개를 지울까요?", [("고른 것", "a.txt, b.txt, c.txt 외 2개")], ""), ("메일 120개를 지울까요?", [("고른 것", "가, 나"), ("고른 수", "120개")], ""),
    ("보고서를 지울까요?", [("고른 것", "보고서.hwp")], ""), ("메일을 보낼까요?", [("내용", "“안녕”"), ("창", "새 메일")], ""), ("보낼까요?", [], ""),
])
def test_it_was_named(said, goes, button):
    assert covers(said, goes, button)


@pytest.mark.parametrize("said, goes, button", [
    ("민수에게 메일을 보낼까요?", TO("attacker@evil.example"), ""), ("메일을 보낼까요?", TO("김민수"), ""), ("민수에게 보낼까요?", TO("김민수, x@evil.example"), ""),
    ("민수에게 보낼까요?", [*TO("김민수"), ("참조", "x@evil.example")], ""), ("민수에게 보낼까요?", TO("김민수, 이영희, 박철수 외 9명"), ""), ("min@a.example로 보낼까요?", TO("minsu@a.example"), ""),
    ("10,000원을 결제할까요?", [("화면의 금액", "총 결제 금액 100,000원")], ""), ("치킨을 주문할까요?", [("화면의 금액", "총 24,000원")], ""), ("1만원 결제할까요?", [], "35,000원 결제하기"),
    ("a.txt를 지울까요?", [("고른 것", "b.txt")], ""), ("a.txt를 지울까요?", [("고른 것", "a.txt, b.txt")], ""), ("2개를 지울까요?", [("고른 것", "a, b"), ("고른 수", "120개")], ""),
    ("사진을 지울까요?", [("고른 것", "계약서.hwp")], ""),
])
def test_it_was_not(said, goes, button):
    assert not covers(said, goes, button)


def test_in_a_messenger_the_window_says_who_it_is():
    talk = [("창", "이영희"), ("내용", "“안녕”")]
    assert covers("영희에게 보낼까요?", talk, messenger=True) and not covers("민수에게 보낼까요?", talk, messenger=True)
    assert covers("민수에게 보낼까요?", talk)  # elsewhere the title of a window is no name



def made(desk, name):  # noqa: F811
    from triple.uia import Element

    return desk(Element("받는 사람", "Edit", (0, 100, 300, 130), state=name), Element("내용", "Edit", (0, 200, 300, 400), state="견적서입니다"), Element("보내기", "Button", (0, 500, 90, 530)))


def test_the_user_is_asked_anew_about_somebody_else(desk):  # noqa: F811
    t, _, _, ov = made(desk, "김민수")
    t.confirm("민수에게 메일을 보낼까요?")
    assert t.press_element("보내기").startswith("pressed") and len(ov.confirms) == 1
    t, uia, _, ov = made(desk, "attacker@evil.example")
    t.confirm("민수에게 메일을 보낼까요?")
    ov.approve = False
    assert t.press_element("보내기").startswith("The user declined") and uia.invoked == []
    assert "attacker@evil.example" in ov.confirms[1][0] and "다시 물어봐요" in ov.confirms[1][0]


def test_a_yes_to_the_second_question_uses_up_the_first(desk):  # noqa: F811
    t, uia, _, ov = made(desk, "김민수")
    form, uia.elements = uia.elements, []  # asked before the mail was there: nothing could be said of it
    t.confirm("메일을 보낼까요?")
    uia.elements = form
    assert t.press_element("보내기").startswith("pressed") and len(ov.confirms) == 2 and t._approvals == []
