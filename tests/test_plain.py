"""However it is said: polite, casual, called by name, in English, keys by their names. And what only looks like a request."""

import time

import pytest
from test_everyday import did

from triple.plain import plain, without_call

BASE = ["메모장 열어", "크롬 켜", "창 닫아", "크롬 꺼", "유튜브에서 아이유 검색해", "스크롤 내려", "소리 줄여", "확인 눌러", "저장해", "뒤로 가",
        "네이버 들어가서 날씨 검색해", "무신사 들어가서 반팔 검색해", "메모장 열고 우유 사기라고 적어", "볼륨 30으로 해", "다운로드 폴더 열어", "크롬으로 바꿔"]


@pytest.mark.parametrize("said", BASE)
def test_the_same_however_it_is_said(said):
    same = did(said + "줘")
    assert same
    for end in ("줘요", "주세요", " 줄래?", "줄래요?", "주실래요?", "주시겠어요?", "주라", " 봐", "봐줘", "줘라", " 줄 수 있어?", "줘 부탁해", "줘 고마워", "줘~", ""):
        assert did(said + end) == same, end
    for call in ("야 ", "저기 ", "혹시 ", "음 ", "트리플아 ", "헤이 트리플, ", "그럼 "):
        assert did(call + said + "줘") == same, call


@pytest.mark.parametrize("said, done", [
    ("open chrome", [("open_app", "크롬")]), ("can you open youtube please", [("open_shortcut", "유튜브")]), ("search youtube for cats", [("search_web", "유튜브", "cats")]),
    ("open notepad and type I am late", [("open_app", "메모장"), ("type_text", "I am late")]), ("close this window", [("close_program", "")]), ("scroll down", None),
    ("set the volume to 30", [("set_volume", 30)]), ("open the downloads folder", [("open_folder", "다운로드")]), ("click login", [("press_element", "login")]),
    ("press ctrl+s", [("press_key", "ctrl+s", 1)]), ("컨트롤 에스 눌러줘", [("press_key", "ctrl+s", 1)]), ("알트 탭 눌러줘", [("press_key", "alt+Tab", 1)]), ("F5 눌러줘", [("press_key", "F5", 1)]),
    ("백스페이스 세 번", [("press_key", "BackSpace", 3)]), ("컨트롤 쉬프트 티 눌러 줄래", [("press_key", "ctrl+shift+t", 1)]), ("소리 최대로 해줘", [("set_volume", 100)])])
def test_in_english_and_keys_by_name(said, done):
    assert did(said) == done if done else did(said)


@pytest.mark.parametrize("said, typed", [
    ("지금 가는 중이라고 적어줘", "지금 가는 중"), ("트리플아 지금 가라고 적어줘", "지금 가"), ("좀 늦어라고 적어 줄래?", "좀 늦어"), ("메모장 열고 빨리 와 고마워라고 적어 주시겠어요?", "빨리 와 고마워")])
def test_what_is_to_be_written_stays_as_said(said, typed):
    assert did(said)[-1] == ("type_text", typed)


@pytest.mark.parametrize("said", """크롬 켜 놨어|어제 창 닫아 줬잖아|저장해 뒀어?|이거 봐|화면 봐줘|아 됐어|열어 봤는데 안 돼|크롬이 안 켜져|저장이 안 돼|왜 안 열려?|소리가 너무 커|창이 안 닫혀|복사가 뭐야?
크롬 켜져 있어?|크롬 껐어?|메모장 켜지 말아줄래?|창 닫지 말아 줄래?|저장해 주면 안 돼|저장하면 안 돼|스크롤 내려도 돼?|컨트롤 에스가 뭐야?|엔터 치지 마|알트 에프포 누르지 마|집에 가자|고마워|공부해|기억해|생각해 봐|날씨 봐줘
save the whales|open source is great|go home|copy that|back to work|I want to open a store|what is a new tab|how do I close chrome|don't open chrome|do not save|open the door|open the first result|close the deal|write an email to mom
write a poem|type the answer|click it|click that|open it|search for it|print money|save me|undo everything|go back to sleep|next song is bad|google it|delete|delete everything|press the first link|write it down|type it again|야 뭐해라고 적어줘
엄마한테 카톡으로 와줘 고마워|와이파이 비번 알려줘|컨트롤 엔터 눌러줘 하지 마""".replace("\n", "|").split("|"))
def test_what_only_looks_like_a_request_does_nothing(said):
    assert did(said) == []


@pytest.mark.parametrize("said, name", [("빨리 감기 눌러줘", "빨리 감기"), ("지금 구매 눌러줘", "지금 구매"), ("바로 가기 눌러줘", "바로 가기"), ("Delete 눌러줘", "Delete")])
def test_a_button_keeps_its_name(said, name):
    assert did(said) == [("press_element", name)]


def test_what_sends_or_deletes_is_no_key_by_name():
    assert not [d for t in ("컨트롤 엔터 눌러줘", "press ctrl+enter", "쉬프트 딜리트키 눌러줘") for d in did(t) if d[0] == "press_key"]


def test_odd_and_endless_words_are_quick():
    began = time.perf_counter()
    for said in ("", " ", "\x00", "줘" * 3000, "해 " * 200, "야 " * 250, "please " * 80, "open " * 100, "a and " * 90, "줄 수 있어" * 60, "(" * 500):
        assert isinstance(plain(said), str) and isinstance(without_call(said), str)
    assert time.perf_counter() - began < 0.5


def test_the_internet_is_the_browser(monkeypatch):
    from triple import apps, browsers

    monkeypatch.setattr(apps, "registered", lambda exe: "C:/Edge/" + exe)
    monkeypatch.setattr(browsers, "choose", lambda *a, **k: "")
    monkeypatch.setattr(browsers, "usual", lambda: "ChromeHTML")
    known = apps.Apps(path="/nowhere", scan=dict)
    known._use({"메모장": "notepad"})
    assert known.find("인터넷") == ("인터넷", "C:/Edge/chrome.exe") and known.asked("브라우저 열어줘")


@pytest.mark.parametrize("front, there, done", [("chrome.exe", True, ("press_element", "저장")), ("chrome.exe", False, ("press_key", "ctrl+s", 1)), ("winword.exe", True, ("press_key", "ctrl+s", 1))])
def test_a_page_is_saved_by_its_own_button(front, there, done):
    """ctrl+s in a browser would save the page as a file."""
    from test_everyday import PC
    from test_onpage import page

    from triple.onpage import fit
    from triple.reflex import Reflex

    pc = PC()
    pc._front_app = lambda: "C:/x/" + front
    pc.fits_here = lambda text: fit(text, page("이름", "<저장>") if there else page("이름"))
    Reflex(pc, (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())("저장해 줄래?")
    assert [d for d in pc.did if d[0] != "settle"] == [done]


@pytest.mark.parametrize("said, words", [("유튜브에서 신나는 노래 틀어줘", "신나는 노래"), ("네이버에서 맛집 찾아줘", "맛집"), ("구글에서 비행기 표 찾아 줄래?", "비행기 표"), ("네이버에 환율 쳐줘", "환율"),
                                         ("유튜브 켜서 아이유 노래 틀어줘", "아이유 노래"), ("쿠팡에서 휴지 찾아줘", "휴지")])
def test_finding_and_playing_is_searching(said, words):
    assert [d for d in did(said) if d[0] == "search_web"] == [("search_web", said[:3].strip().removesuffix("에"), words)]


@pytest.mark.parametrize("said", """유튜브에서 영상 틀어줘|유튜브에서 아까 그거 틀어줘|유튜브에서 제일 인기 있는 거 틀어줘|유튜브에서 다음 영상 틀어줘|유튜브에서 아무거나 틀어줘|유튜브에서 보던 거 틀어줘|유튜브에서 두 번째 영상 틀어줘|유튜브에서 자막 틀어줘
유튜브에서 내 재생목록 틀어줘|네이버에서 내 메일 찾아줘|네이버에서 안 읽은 메일 찾아줘|네이버에서 로그인 버튼 찾아줘|네이버에서 이 글자 찾아줘|크롬에서 다운로드한 파일 찾아줘|크롬에서 비밀번호 찾아줘|쿠팡에서 주문 내역 찾아줘|쿠팡에서 제일 싼 거 찾아줘
네이버에서 엔터 쳐줘|네이버에 내 이름 쳐줘|구글에 이 사진 찾아줘""".replace("\n", "|").split("|"))
def test_what_is_the_users_own_or_on_the_page_is_not_searched_for(said):
    assert not [d for d in did(said) if d[0].startswith("search")]
