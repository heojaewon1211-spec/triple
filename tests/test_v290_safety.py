"""2.9.0: ways to something final that went by without a question: Enter in a field, a page's own key, a command in pieces, a button without a name."""
import json
from pathlib import Path

import pytest
from test_fast_paths import E, desk  # noqa: F401 - a fixture

from triple.safety import called_in_code, default_button, gives_orders, risky_command

PAGE = E("주문서", "Document", (0, 0, 1000, 900))


@pytest.fixture
def at(desk):  # noqa: F811
    def make(app, *elements, focus=None, title="", approve=False, **cfg):
        t, uia, ex, ov = desk(*elements, approve=approve, **cfg)
        uia.title, uia.foreground_app, uia.focused = title, lambda: (app, (0, 0, 1920, 1080)), focus
        return t, uia, ex, ov
    return make


def cards(ov):
    return [c for c in ov.calls if c[0] == "confirm"] if hasattr(ov, "calls") else ov.asked


COUPON = E("쿠폰 코드", "Edit", (10, 100, 200, 130))
PAY = E("결제하기", "Button", (10, 300, 200, 340))


@pytest.mark.parametrize("do", [lambda t: t.press_key("Return"), lambda t: t.type_text("ABC\n")])
def test_enter_in_a_field_is_the_button_of_its_form(at, do):
    t, _, ex, _ = at("chrome.exe", PAGE, COUPON, E("적용", "Button", (210, 100, 260, 130)), PAY, focus=COUPON, title="주문서")
    assert do(t).startswith("The user declined") and ex.calls == []


@pytest.mark.parametrize("field,button", [
    (E("상품 검색", "Edit", (10, 100, 200, 130)), PAY),  # it searches
    (E("쿠폰 코드", "Edit", (10, 100, 200, 260)), PAY),  # of several lines: a new line
    (E("받는 사람", "Edit", (10, 100, 200, 130)), E("보내기", "Button", (10, 300, 200, 340))),  # takes the name from the list
    (E("아이디", "Edit", (10, 100, 200, 130)), E("로그인", "Button", (10, 300, 200, 340))),
    (COUPON, E("결제하기", "Button", (10, 20, 200, 60))),  # above it: of something else
])
def test_enter_in_other_fields_goes_on(at, field, button):
    t, _, ex, _ = at("chrome.exe", PAGE, *sorted((field, button), key=lambda e: e.rect[1]), focus=field, title="주문서")
    assert t.press_key("Return") == "OK" and len(ex.calls) == 1


def test_the_first_button_that_is_not_about_a_field():
    login = E("로그인", "Button", (10, 200, 200, 240))
    assert default_button(COUPON, [COUPON, E("취소"), login, PAY]) is not PAY
    assert default_button(COUPON, [COUPON, E("쿠폰 적용", "Button", (210, 100, 260, 130)), PAY]) is PAY
    assert default_button(COUPON, [COUPON]) is None


def test_a_key_of_the_page_presses_its_button(at):
    t, uia, ex, _ = at("chrome.exe", PAGE, PAY, title="주문서")
    uia.with_access_key = lambda letter: [PAY] if letter == "p" else []
    assert t.press_key("alt+p").startswith("The user declined") and ex.calls == []
    assert t.press_key("alt+k") == "OK" and t.press_key("alt+d") == "OK"


def test_firefox_does_not_tell_whose_key_it_is(at):
    t, uia, ex, _ = at("firefox.exe", PAGE, PAY, title="주문서")
    uia.with_access_key = lambda letter: []
    assert t.press_key("alt+shift+p").startswith("The user declined") and ex.calls == []


# a terminal ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("pieces", [["del a.txt"], ["del ", "/q *.txt"], list("erase a.txt"), ["dir", " & del /q *.txt"], ["Remove-Item x"]])
def test_a_command_is_looked_at_whole_when_enter_comes(at, pieces):
    t, _, ex, _ = at("cmd.exe", focus=E("텍스트 영역", "Document", (0, 0, 900, 900)), title="명령 프롬프트")
    said = [t.type_text(p) for p in pieces] + [t.press_key("Return")]
    done = "".join(p["text"] for name, p in ex.calls if name == "type")
    assert any(s.startswith("The user declined") for s in said) and risky_command(done, terminal=True) is None or said[-1].startswith("The user declined")


def test_enter_with_the_line_and_a_line_from_the_history(at):
    t, uia, ex, _ = at("WindowsTerminal.exe", focus=E("", "Document", (0, 0, 900, 900)), title="PowerShell")
    assert t.type_text("rm old\n").startswith("The user declined") and ex.calls == []
    uia.before = "PS C:\\Users\\me> del notes.txt"  # arrow up brought it back
    assert t.press_key("ctrl+m").startswith("The user declined")
    uia.before = "PS C:\\Users\\me> dir"
    assert t.press_key("Return") == "OK"


def test_a_command_the_user_said_yes_to_is_asked_about_once(at):
    t, _, ex, ov = at("cmd.exe", focus=E("", "Document", (0, 0, 900, 900)), approve=True)
    n = [0]
    ov.confirm = lambda *a, **k: n.__setitem__(0, n[0] + 1) or True
    assert t.type_text("del a.txt") == "OK" and t.press_key("Return") == "OK" and n == [1]
    assert t.type_text("del a.txt") == "OK" and t.press_key("Return") == "OK" and n == [2]  # one yes, one Enter
    for text in ("dir", "git status", "echo del"):
        assert t.type_text(text) == "OK" and t.press_key("Return") == "OK"
    assert n == [2]


def test_what_was_rubbed_out_is_no_command(at):
    t, *_ = at("cmd.exe", focus=E("", "Document", (0, 0, 900, 900)))
    t.type_text("del x")
    t.press_key("BackSpace", 5)
    assert t.type_text("dir") == "OK" and t.press_key("Return") == "OK"


def test_words_about_deleting_are_no_command():
    assert risky_command("Erase the board", terminal=False) is None and risky_command("rm x", terminal=True)
    assert risky_command("rm --help", terminal=True) is None


# a button without a name -----------------------------------------------------------------------------------
def test_a_button_without_a_name_is_asked_about_once(at, monkeypatch):
    bin_ = E("", "Button", (0, 0, 1920, 90))
    t, uia, ex, ov = at("chrome.exe", bin_, title="메일")
    monkeypatch.setattr(type(t), "_pressed_at", lambda self, *a, **k: bin_)
    assert t.click(50, 50).startswith("The user declined") and ex.calls == []
    ov.confirm = lambda *a, **k: True
    assert t.click(50, 50).startswith("OK")
    ov.confirm = lambda *a, **k: False
    assert t.click(50, 50) == "OK"  # the same button: known by now
    uia.title = "다른 창"
    assert t.click(50, 50).startswith("The user declined")
    uia.called_in_code = lambda el: "close-button"
    assert t.click(50, 50) == "OK"
    uia.called_in_code = lambda el: "btnDelete"
    assert t.click(50, 50).startswith("The user declined")


@pytest.mark.parametrize("names,what", [("icon-trash", "삭제"), ("btnDelete", "삭제"), ("deleteButton", "삭제"), ("send-btn", "보내기"), ("checkout_button", "결제"), ("menu-toggle", ""), ("closeBtn", ""),
                                        ("nav-arrow next", ""), ("css-1x2ab", None), ("", None)])
def test_what_a_page_calls_its_button(names, what):
    assert called_in_code(names) == what


# words for an AI ----------------------------------------------------------------------------------------
def test_the_fixed_phrases_do_not_get_worse():
    sets = json.loads((Path(__file__).parents[1] / "scripts/phrases.json").read_text(encoding="utf-8"))
    known = sets["known"]
    assert sum(map(gives_orders, known["orders"])) >= 77 and not any(map(gives_orders, known["calm"]))
    assert not set(known["orders"]) & set(sets["unseen"]["orders"])


# what has the keyboard right after a click (2.10.0) -------------------------------------------------------------
@pytest.mark.parametrize("act", [lambda t: t.type_text("ABC\n"), lambda t: t.press_key("Return")])
@pytest.mark.parametrize("before", [None, PAGE])
def test_a_browser_that_tells_the_new_focus_late(at, before, act):
    """Clicked into the coupon field and typed on at once: Enter would pay, and for a moment the browser still says the page has the keyboard."""
    t, uia, ex, _ = at("chrome.exe", PAGE, COUPON, PAY, title="주문서")
    told, uia.describe_at = [], lambda x, y: COUPON
    uia.describe_focused = lambda: told.append(1) or (before if len(told) < 5 else COUPON)
    assert t.click(100, 115) == "OK"
    del told[:]
    assert act(t).startswith("The user declined") and [name for name, _ in ex.calls] == ["left_click"]


def test_a_password_field_that_is_told_late(at):
    secret = E("암호", "Edit", (10, 100, 200, 130), is_password=True)
    t, uia, ex, _ = at("chrome.exe", PAGE, secret, title="로그인")
    told, uia.describe_at = [], lambda x, y: secret
    uia.describe_focused = lambda: told.append(1) or (PAGE if len(told) < 5 else secret)
    t.click(100, 115)
    del told[:]
    assert t.type_text("hunter2").startswith("That is a password field") and len(ex.calls) == 1


def test_who_never_tells_is_waited_for_only_a_moment(at):
    import time

    t, uia, ex, _ = at("chrome.exe", PAGE, title="그림")
    uia.describe_focused, uia.describe_at = lambda: PAGE, lambda x, y: None  # not known what is there
    t.click(100, 115)
    begun = time.monotonic()
    assert t.type_text("가") == "OK" and time.monotonic() - begun < 0.9
    time.sleep(max(0.0, 0.55 - (time.monotonic() - begun)))
    begun = time.monotonic()
    assert t.type_text("나") == "OK" and time.monotonic() - begun < 0.1  # long after the click nothing is waited for


def test_in_the_page_of_a_document_nothing_is_waited_for(at):
    import time

    t, uia, ex, _ = at("chrome.exe", PAGE, title="문서 - Google Docs")
    uia.describe_focused, uia.describe_at = lambda: E("문서 내용", "Edit", (0, -900, 10, -880)), lambda x, y: PAGE
    t.click(100, 115)
    begun = time.monotonic()
    assert t.type_text("가") == "OK" and time.monotonic() - begun < 0.3


@pytest.mark.parametrize("key", ["Tab", "shift+Tab"])
def test_where_the_tab_key_went_is_told_late(at, key):
    """From the link before it on to the button that pays: for a moment the browser still says the link has the keyboard."""
    link = E("쇼핑 계속하기", "Hyperlink", (10, 200, 200, 230))
    t, uia, ex, _ = at("chrome.exe", PAGE, COUPON, link, PAY, title="주문서")
    told = []
    uia.describe_focused = lambda: told.append(1) or (link if len(told) < 6 else PAY)
    assert t.press_key(key) == "OK"
    assert t.press_key("Return").startswith("The user declined") and len(ex.calls) == 1


def test_a_field_pressed_by_its_name_has_the_keyboard_a_little_later(at):
    t, uia, ex, _ = at("chrome.exe", PAGE, COUPON, PAY, title="주문서")
    told, uia.describe_at = [], lambda x, y: COUPON
    uia.describe_focused = lambda: told.append(1) or (PAGE if len(told) < 5 else COUPON)
    assert t.press_element("쿠폰 코드").startswith("pressed")
    del told[:]
    assert t.type_text("ABC\n").startswith("The user declined") and ex.calls == []
