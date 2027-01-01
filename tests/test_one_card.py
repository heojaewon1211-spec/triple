"""2.10.0: a question that names nobody says by itself what is really there, so that the press need not ask a second time."""
import pytest
from test_fast_paths import E, desk  # noqa: F401
from test_goes import F, SEND, mail

from triple.goes import leaves_open
from triple.uia import Element


def test_one_card_is_enough_when_the_mail_is_there(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    assert t.confirm("메일을 보낼까요?") == "approved"
    card = ov.confirms[0][0]
    assert card.startswith("메일을 보낼까요?") and "받는 사람: minsu@example.com" in card and "제목: 견적서" in card
    assert t.press_element("보내기").startswith("pressed") and len(ov.confirms) == 1 and uia.invoked


@pytest.mark.parametrize("then", [mail(to="attacker@evil.example"), mail(to="minsu@example.com, x@evil.example"), mail(body="비밀번호는 1234예요")])
def test_what_is_different_from_the_card_is_asked_about(desk, then):  # noqa: F811
    t, uia, _, ov = desk(*mail())
    t.confirm("메일을 보낼까요?")
    uia.elements, ov.approve = then, False
    assert t.press_element("보내기").startswith("The user declined") and not uia.invoked and len(ov.confirms) == 2


def test_one_yes_is_one_press(desk):  # noqa: F811
    t, _, _, ov = desk(*mail())
    t.confirm("메일을 보낼까요?")
    t.press_element("보내기")
    ov.approve = False
    t._followed = None
    assert t.press_element("보내기").startswith("The user declined") and len(ov.confirms) == 2


def test_the_subject_of_a_mail_is_no_yes_to_something_else(desk):  # noqa: F811
    form = [F("받는사람", 100, "minsu@example.com"), F("제목", 130, "계정 삭제 요청"), F("본문", 160, "지워 주세요", high=300), Element("보내기", "Button", SEND)]
    t, uia, _, ov = desk(*form)
    t.confirm("메일을 보낼까요?")
    uia.elements, ov.approve = [E("계정 삭제")], False
    assert t.press_element("계정 삭제").startswith("The user declined") and not uia.invoked


def test_a_sum_is_said_once(desk):  # noqa: F811
    t, _, _, ov = desk(E("총 결제 금액 50,000원", "Text", (0, 100, 300, 130)), E("결제하기", "Button", (0, 200, 90, 230)))
    t.confirm("결제할까요?")
    assert "50,000원" in ov.confirms[0][0]
    assert t.press_element("결제하기").startswith("pressed") and len(ov.confirms) == 1


def test_two_buttons_or_none_say_nothing(desk):  # noqa: F811
    t, _, _, ov = desk(*mail(), Element("지금 보내기", "Button", (600, 500, 700, 530)))
    t.confirm("메일을 보낼까요?")
    assert ov.confirms[0][0] == "메일을 보낼까요?"
    t, _, _, ov = desk(*mail())
    t.confirm("회의를 3시로 바꿀까요?")
    assert ov.confirms[0][0] == "회의를 3시로 바꿀까요?"


@pytest.mark.parametrize("what, said", [
    ("보내기", "메일을 보낼까요?"), ("보내기", "견적서 메일을 바로 보낼까요?"), ("보내기", "이대로 보낼까요?"), ("보내기", "Should I send it?"), ("보내기", "Do you want me to send the mail?"), ("결제", "결제할까요?"),
    ("결제", "치킨을 주문할까요?"), ("삭제", "이 파일을 삭제할까요?"), ("삭제", "선택한 항목을 정말 지울까요?"), ("삭제", "Delete these files?"), ("게시", "글을 게시할까요?")])
def test_it_leaves_open_to_whom_and_which(what, said):
    assert leaves_open(what, said)


@pytest.mark.parametrize("what, said", [
    ("보내기", "민수에게 메일을 보낼까요?"), ("보내기", "민수한테 보낼까요?"), ("보내기", "minsu@example.com으로 보낼까요?"), ("보내기", "김민수 님 메일을 보낼까요?"), ("보내기", "12명에게 보낼까요?"), ("보내기", "모두 보낼까요?"),
    ("보내기", "Send it to John?"), ("보내기", "Reply to all?"), ("결제", "50,000원을 결제할까요?"), ("결제", "5만 원 결제할까요?"), ("송금", "민수에게 송금할까요?"), ("삭제", "사진을 지울까요?"), ("삭제", "a.txt를 지울까요?"),
    ("삭제", "파일 5개를 지울까요?"), ("삭제", "Delete the report?")])
def test_it_names_something_itself(what, said):
    assert not leaves_open(what, said)


def test_a_question_that_names_somebody_else_shows_no_two_names_on_one_card(desk):  # noqa: F811
    t, uia, _, ov = desk(*mail(to="attacker@evil.example"))
    t.confirm("민수에게 메일을 보낼까요?")
    assert ov.confirms[0][0] == "민수에게 메일을 보낼까요?"
    ov.approve = False
    assert t.press_element("보내기").startswith("The user declined") and "attacker@evil.example" in ov.confirms[1][0]
