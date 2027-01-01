"""2.9.0: what is in a bank's window is nobody else's business: black in the picture and untold, until the user says yes."""
import asyncio

import pytest
from PIL import Image
from test_fast_paths import E, desk  # noqa: F401

import triple.uia as mod
from triple.config import Config
from triple.safety import is_a_bank
from triple.screen import Geometry

GEO = Geometry(0, 0, 200, 100, 1.0)
BANK = "신한은행 - Chrome"


def at_the_bank(desk, *things, **cfg):  # noqa: F811
    t, uia, ex, ov = desk(*(things or (E("잔액 1,234,567원", "Text"), E("이체"))), **cfg)
    uia.title, uia.foreground_app, uia.foreground_handle = BANK, lambda: ("chrome.exe", (0, 0, 1920, 1080)), lambda: 77
    return t, uia, ex, ov


def test_a_no_keeps_it_hidden_and_is_asked_once(desk):  # noqa: F811
    t, _, _, ov = at_the_bank(desk)
    ov.approve = False
    for look in (t.list_elements, t.read_page, lambda: t.find_element("잔액"), t.list_elements):
        said = look()
        assert said.startswith("Private: the window of a bank") and "1,234" not in said
    assert len(ov.confirms) == 1 and "은행 창" in ov.confirms[0][0] and "10분" in ov.confirms[0][0]
    assert t.names_in_front() == "" and t.text_ahead() == "" and not t.words_in_front() and t._came_up() == ""


def test_a_yes_shows_it_for_ten_minutes(desk, monkeypatch):  # noqa: F811
    t, uia, _, ov = at_the_bank(desk)
    ov.approve = True
    assert "이체" in t.list_elements() and "이체" in t.list_elements() and len(ov.confirms) == 1
    assert t.press_element("이체").startswith("Blocked")  # to see is not to press
    uia.foreground_handle = lambda: 78  # another window of the bank
    ov.approve = False
    assert t.list_elements().startswith("Private")
    uia.foreground_handle = lambda: 77
    t._banks = {n: (may, until - 601) for n, (may, until) in t._banks.items()}
    assert t.list_elements().startswith("Private") and len(ov.confirms) == 3


def test_no_names_come_out_of_it_by_pressing(desk):  # noqa: F811
    t, _, ex, ov = at_the_bank(desk, E("김민수 010-1234"), E("김민수 어머니"), E("김민수", "Edit"), E("김민수 회사", "Edit"))
    for said in (t.press_element("김민수"), t.type_into("김민수", "가"), t.press_through()):
        assert said.startswith("Blocked") and "어머니" not in said and "회사" not in said
    assert not ov.confirms


def test_it_can_be_switched_off_and_other_windows_are_as_ever(desk):  # noqa: F811
    for more in ({"mask_banks": False}, {"bank_presses": "ask"}):
        t, _, _, ov = at_the_bank(desk, **more)
        assert "이체" in t.list_elements() and not ov.confirms
    t, _, _, ov = desk(E("저장"))
    assert "저장" in t.list_elements() and not ov.confirms


class Banks:
    def __init__(self, *places): self.places, self.asked = places, []

    def password_rects(self): return []

    def bank_places(self, shown=()):
        self.asked.append(list(shown))
        if not self.places:
            raise OSError("not known")
        return [p for n, p in enumerate(self.places) if n not in shown]


def test_its_window_is_black_in_the_picture():
    white = Image.new("RGB", (200, 100), "white")
    uia = Banks((0, 0, 99, 99), (150, 0, 199, 99))
    got = mod.privacy_mask(white, GEO, Config(), uia)
    assert [got.getpixel((x, 50)) for x in (50, 120, 170)] == [(0, 0, 0), (255, 255, 255), (0, 0, 0)]
    assert mod.privacy_mask(white, GEO, Config(), uia, shown=[0]).getpixel((50, 50)) == (255, 255, 255)
    assert mod.privacy_mask(white, GEO, Config(mask_passwords=False), Banks()).getbbox() is None  # not known where: nothing is shown
    assert mod.privacy_mask(white, GEO, Config(mask_banks=False), Banks()).getpixel((1, 1)) == (255, 255, 255)
    assert mod.privacy_mask(white, GEO, Config(bank_presses="ask"), Banks()).getpixel((1, 1)) == (255, 255, 255)


def test_where_the_windows_of_banks_are(monkeypatch):
    windows = [(1, (0, 0, 50, 100), True), (2, (0, 0, 200, 100), True), (3, (20, 20, 60, 60), False), (4, (0, 0, 9, 9), False)]
    names = {1: ("notepad.exe", "메모장"), 2: ("chrome.exe", BANK), 3: ("chrome.exe", "확인"), 4: ("kbbank.exe", "")}
    monkeypatch.setattr(mod, "_top_windows", lambda: windows)
    monkeypatch.setattr(mod, "_process_of", lambda n: n)
    monkeypatch.setattr(mod, "_title_of", lambda n: names[n][1])
    monkeypatch.setattr(mod, "_user32", lambda: type("U", (), {"GetAncestor": staticmethod(lambda n, how: 2 if n == 3 else n)}))
    uia = mod.WindowsUIA(auto=object())
    uia._on_windows, uia._process_path = True, lambda pid: names[pid][0]
    assert uia.bank_places() == [(50, 0, 200, 100)] and uia.banks_hidden  # only what can be seen of it; what lies behind it is hidden anyway
    windows[:] = [windows[2], windows[0], windows[1]]
    assert uia.bank_places() == [(20, 20, 60, 60), (50, 0, 200, 100)]  # a question of the bank's window belongs to it
    assert uia.bank_places([2]) == [] and not uia.banks_hidden


@pytest.mark.parametrize("title", ["KB국민은행 - 개인뱅킹", "신한은행 | 이체", "우리은행", "카카오뱅크", "케이뱅크", "토스증권", "키움증권 - 계좌", "PayPal: Summary", "이메일 변경 - 하나은행", "업비트 - 자산", "새마을금고 인터넷뱅킹", "Online Banking | Chase"])
def test_these_are_banks(title):
    assert is_a_bank("chrome.exe", f"{title} - Chrome")


@pytest.mark.parametrize("title", ["네이버 증권", "네이버페이 증권", "삼성전자 - 네이버페이 증권", "은행나무 축제", "받은편지함 (3) - 은행 거래 안내", "[은행] 이자 안내 - a@gmail.com - Gmail", "수학 문제은행", "은행원 되는 법 - 티스토리",
                                   "혈액은행", "은행 금리 비교 - 네이버 검색", "은행 계좌 정리 - Google 스프레드시트", "은행 API 질문 - ChatGPT", "날씨", "은행동 맛집 지도"])
def test_these_are_not(title):
    assert not is_a_bank("chrome.exe", f"{title} - Chrome")


def test_claude_is_told_why_it_is_black(monkeypatch):
    from triple.direct import DirectTools
    from triple.mcp_server import create_server

    asked = []
    monkeypatch.setattr(DirectTools, "screenshot", lambda self, frame=None: Image.new("RGB", (32, 18)))
    monkeypatch.setattr(DirectTools, "unseen", lambda self: asked.append(1) or DirectTools.BANK_HIDDEN)
    got = asyncio.run(create_server(Config()).call_tool("screenshot", {}))
    said = " ".join(getattr(c, "text", "") or "" for c in getattr(got, "content", got if not isinstance(got, tuple) else got[0]))
    assert "Private: the window of a bank" in said and "locked" not in said and asked == [1]
