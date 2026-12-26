"""2.7, part 7: sooner on the phone. A simple sentence needs no Claude, an app is opened while Claude still writes, and one step ends when the next can begin."""
import threading

import pytest
from test_fast_paths import desk  # noqa: F401
from test_v170 import events, wait
from test_v270_phonehands import T, phone  # noqa: F401

from triple import headstart as H
from triple.instant import ON_THE_PHONE, make_open_runner
from triple.reflex import Reflex


@pytest.fixture
def reflex(phone):  # noqa: F811
    r = Reflex(phone.direct, (0, 0))
    r.there = phone.hands
    return r


@pytest.mark.parametrize("said, step", [
    ("폰에서 유튜브 열어줘", {"open": "YouTube"}), ("폰에서 카톡 켜줘", {"open": "카카오톡"}), ("내 폰으로 네이버를 열어", {"open": "네이버"}), ("휴대폰에서 설정 앱 열어 줘.", {"open": "설정"}),
    ("핸드폰 홈으로 가줘", {"key": "home"}), ("폰에서 뒤로 가줘", {"key": "back"}), ("폰 홈 화면으로", {"key": "home"}),
    ("폰에서 토스 열어줘", None), ("폰에서 블루투스 켜줘", None), ("폰에서 유튜브 열고 고양이 검색해줘", None), ("폰에서 설정에서 와이파이 켜줘", None), ("폰에서 유튜브 열지 마", None),
    ("폰에서 노래 틀어줘", None), ("폰에서 뭐 해?", None), ("폰에서 메모장 열어줘", None), ("폰에서 고양이 검색해줘", None), ("폰에서 저장 눌러줘", None), ("폰에서 스크롤 내려줘", {"scroll": "down"})])
def test_what_is_done_on_the_phone_at_once(reflex, said, step):
    got = reflex.there.simple(said)
    assert (got and got[1]) == step
    plan = reflex.plan(said)
    assert (plan is None) == (step is None)  # and never on the PC


def test_it_is_opened_there_and_a_failure_is_claudes(reflex):
    pretend = reflex.there._phone()
    pretend.screens["com.google.android.youtube"] = [T("Search")]
    assert reflex("폰에서 유튜브 열어줘") == "폰에서 YouTube 열기" and pretend.did == [("open", {"app": "com.google.android.youtube"})]
    pretend.stopped = True
    assert reflex("폰에서 유튜브 열어줘") == "폰에서 YouTube 열기: 멈췄어요"


def test_what_did_not_open_is_claudes(reflex, monkeypatch):
    monkeypatch.setattr("triple.phonehands.time.sleep", lambda s: None)
    assert reflex("폰에서 유튜브 열어줘") is None  # nothing of it came up


def test_a_phone_that_is_away_is_asked_once_not_at_every_word(reflex, monkeypatch):
    from triple.android import PhoneError

    asked = []

    def gone(name=""):
        asked.append(1)
        raise PhoneError("not found")
    monkeypatch.setattr(reflex.there, "_phone", gone)
    assert [reflex.plan("폰에서 유튜브 열어줘") for _ in range(5)] == [None] * 5 and len(asked) == 1


def test_no_word_about_the_phone_opens_a_site_on_the_pc():
    from types import SimpleNamespace as NS

    opened = []
    direct = NS(cfg=NS(shortcuts={"유튜브": "https://youtube.com"}), open_shortcut=lambda n: opened.append(n) or "OK", apps=NS(asked=lambda t: None))
    run = make_open_runner(direct)
    assert run("폰에서 유튜브", mentioned=True) is None and opened == [] and run.opened is None
    assert run("유튜브", mentioned=True) and opened == ["유튜브"]
    assert not any(ON_THE_PHONE.search(t) for t in ("폰트 바꿔줘", "아이폰 가격 검색해줘", "유튜브 열어줘", "텔레폰 열어줘"))


def test_the_phone_is_told_what_comes_next(phone):  # noqa: F811
    pretend, given = phone, []
    pretend.screens["com.android.settings"] = [T("검색"), T("와이파이", w=1)]
    ask = pretend.ask
    pretend.ask = lambda do, seconds=15, **g: given.append((do, g.pop("until", None))) or ask(do, seconds, **g)
    phone.do({"open": "설정"}, {"press": "검색"}, {"press": "와이파이"}, {"key": "back"})
    assert [g for g in given if g[0] not in ("look", "apps")] == [("open", "검색"), ("press", "와이파이"), ("press", None), ("key", None)]


@pytest.mark.parametrize("size", [1, 5, 1000])
def test_an_app_is_opened_while_claude_writes_the_rest(tmp_path, size):
    opened, did, there = [], [], threading.Event()

    class Hands:
        def words(self): return []
        def step(self, step): did.append(step)
    h = H.HeadStart(tmp_path / "r.json", Hands(), open_there=lambda name: opened.append(name) or there.set())
    for line in events("t", {"steps": [{"open": "카톡"}, {"press": "검색"}]}, "mcp__triple__phone_do", size):
        h.line(line)
    wait(there.is_set)
    assert opened == ["카톡"] and did == []
    for first in ({"press": "보내기"}, {"open": "카톡", "x": 1}, {"key": "home"}):
        for line in events("u", {"steps": [first, {"open": "설정"}]}, "mcp__triple__phone_do", size):
            h.line(line)
    assert opened == ["카톡"] and H.take(tmp_path / "r.json", []) == ([], None)


def test_a_card_answered_at_once_does_not_stay_on_the_phone(monkeypatch):
    from types import SimpleNamespace as NS

    from triple.android import ask_both

    up, gone, told = threading.Event(), threading.Event(), []

    class Aside:
        row, _phones = {}, None
        def ask(self, do, seconds, **g):
            threading.Event().wait(0.3)  # the card takes its time to come
            up.set()
            gone.wait(3)
            return {"answer": "elsewhere"}
        def hang_up(self): told.append("hung up")
        def close(self): ...


    class Work:
        def ask(self, do, seconds):
            told.append(do)
            if up.is_set():  # before that there is nothing to take away
                gone.set()
    said = ask_both(NS(interactive=True, unanswered=False, confirm=lambda *a: True, answer_card=lambda ok: None), Work(), Aside(), "", "c", "t", "b", 60)
    assert said == "yes" and gone.is_set() and told.count("answered") > 1 and told[-1] == "hung up"


@pytest.mark.parametrize("steps, over", [
    ([{"open": "설정"}], True), ([{"open": "설정"}, {"press": "디스플레이"}], True), ([{"open": "설정"}, {"press": "그대로"}], False),
    ([{"open": "설정"}, {"press": "오류 나는 것"}], False), ([{"open": "설정"}, {"type": "우유", "into": "검색"}], True), ([{"open": "설정"}, {"press": "없는 것"}], False),
    ([{"open": "설정"}, {"key": "back"}], False), ([{"open": "설정"}, {"tap": [50, 25]}], False), ([{"open": "설정"}, {"press": "삭제"}], False)])
def test_the_turn_ends_with_the_steps_only_when_it_shows(phone, steps, over):  # noqa: F811
    s = phone.screens
    s["com.android.settings"] = [T(n, at=(0, 60 * i, 100, 60 * i + 50)) for i, n in enumerate(("디스플레이", "그대로", "오류 나는 것", "삭제"))] + [T("검색", "Edit", at=(0, 300, 100, 350))]
    phone.goes = {"디스플레이": lambda p: s.update({p.app: [T("밝기")]}), "오류 나는 것": lambda p: s[p.app].append(T("오류가 났어요", at=(0, 400, 100, 450)))}
    said, _ = phone.hands.do(steps)
    assert phone.hands.surely_done(said, steps) is over, said


def test_a_step_that_cannot_be_read_and_an_app_that_is_new(phone):  # noqa: F811
    phone.screens["com.android.settings"] = [T("밝기")]
    said, _ = phone.hands.do([{"open": "설정"}, {"tap": ["왼쪽", 3]}, {"key": "home"}])
    assert "1. opened" in said and "2. Error: this step" in said and "1 step(s) after it" in said
    row = phone.hands.phones.all()[0]["phone"]
    phone.hands._apps[row] = [{"name": "시계", "app": "clock"}]  # as it was before 설정 was installed
    assert phone.hands.one({"open": "설정"}).startswith("opened")


@pytest.mark.parametrize("said, step", [
    ("안드로이드에서 설정 열어줘", {"open": "설정"}), ("갤럭시에서 설정 켜줘", {"open": "설정"}), ("설정을 폰에서 열어줘", {"open": "설정"}), ("폰에 있는 설정 열어줘", {"open": "설정"}),
    ("폰에서 뒤로가기 눌러줘", {"key": "back"}), ("폰 알림 보여줘", {"key": "notifications"}), ("폰에서 아래로 스크롤해줘", {"scroll": "down"}), ("폰 위로 올려줘", {"scroll": "up"}),
    ("메모 적고 폰에서 열어줘", None), ("폰에서 사진 올려줘", None), ("폰 켜줘", None), ("설정 폰에서 닫아줘", None)])
def test_ways_to_say_it(phone, said, step):  # noqa: F811
    from triple.instant import ON_THE_PHONE

    got = phone.hands.simple(said)
    assert (got and got[1]) == step and ON_THE_PHONE.search(said)


@pytest.mark.parametrize("said", ["안드로이드 스튜디오 열어줘", "갤럭시 스토어 열어줘", "폰트 설정 열어줘"])
def test_programs_of_the_pc_stay_here(said):
    from triple.instant import ON_THE_PHONE

    assert not ON_THE_PHONE.search(said)
