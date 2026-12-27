"""1.5.6: Triple moves while the user is still speaking."""
import time

import pytest

from triple.ahead import Ahead, pieces
from triple.bridge import Bridge
from triple.config import Config
from triple.runtime import write_mode

from test_fast_paths import E, Quiet, desk, reflex  # noqa: F401 - fixtures


class Talk:
    """The live talk of Triple's window; a sentence comes in word by word, as Whisper writes it."""

    def __init__(self, tmp_path, r, mode="drive", **cfg):
        self.out, self.r, self.t = [], r, r.direct
        path = tmp_path / "runtime.json"
        write_mode(mode, path)
        self.did = []
        t = self.t
        t.settle = lambda: None
        t.open_app = lambda name: self.did.append(f"앱 {name}") or f"opened {name}: '' is in front"
        t.open_shortcut = lambda name: self.did.append(f"사이트 {name}") or "opened https://x"
        t.open_folder = lambda name: self.did.append(f"폴더 {name}") or f"opened {name}: '' is in front"
        t.switch_window = lambda name: self.did.append(f"창 {name}") or f"{name!r} is in front"
        t.scroll_front = lambda way, amount, middle: self.did.append(f"스크롤 {way}") or "OK"
        t.type_text = lambda text: self.did.append(f"입력 {text}") or "OK"
        press = t.press_element
        t.press_element = lambda text, wait_s=0.0: self._pressed(text, press(text, 0))
        self.b = Bridge(Config(**cfg), self.out.append, None, Quiet(), lambda a, c: None, run_async=lambda fn: fn(),
                        mode_path=path, reflex=r)
        self.b.ahead._sleep = lambda s: None
        self.b.talking = True

    def _pressed(self, text, result):
        if result.startswith("pressed"):
            self.did.append(f"누름 {text}")
        return result

    def say(self, sentence, final=None):
        """What was done before the end, what after it."""
        self.did.clear()
        self.out.clear()
        self.b.on_start()
        words = sentence.split()
        for n in range(1, len(words) + 1):
            self.b.on_partial_text(" ".join(words[:n]))
        early = list(self.did)
        self.b._decide(final or sentence, called_already=False)
        return early, self.did[len(early):]

    @property
    def to_claude(self):
        return [e["text"] for e in self.out if e["event"] == "heard"]


@pytest.fixture
def talk(tmp_path, reflex):  # noqa: F811
    return lambda *names, mode="drive", **kw: Talk(tmp_path, reflex(*names, **kw)[0], mode)


def test_the_users_own_example(talk):
    """"크롬 들어가서" opens Chrome when it is heard, "이메일에 들어간 후" the mail; the rest waits for the end."""
    t = talk()
    t.b.on_start()
    t.b.on_partial_text("크롬")
    assert t.did == []
    t.b.on_partial_text("크롬 들어가서")
    assert t.did == ["앱 크롬"]
    t.b.on_partial_text("크롬 들어가서 이메일에")
    assert t.did == ["앱 크롬"]
    t.b.on_partial_text("크롬 들어가서 이메일에 들어간 후")
    assert t.did == ["앱 크롬", "사이트 이메일"]
    t.b._decide("크롬 들어가서 이메일에 들어간 후 안 읽은 메일 정리해줘", called_already=False)
    assert t.did == ["앱 크롬", "사이트 이메일"]
    (said,) = t.to_claude
    assert "already did while the user was still speaking: 크롬 열기, 이메일 열기" in said
    assert "only what is left: 안 읽은 메일 정리해줘" in said


# (the sentence, what is on the screen, done while it is spoken, done after it, does Claude get it)
SAID = [
    ("크롬 들어가서 이메일에 들어가줘", "", "앱 크롬|사이트 이메일", "", 0),
    ("크롬에 들어가서 유튜브 들어간 다음에 스크롤 내려줘", "", "앱 크롬|사이트 유튜브|스크롤 down", "", 0),
    ("메모장 열고 계산기 켜줘", "", "앱 메모장|앱 계산기", "", 0),
    ("메모장을 켠 다음 안녕하세요라고 써줘", "", "앱 메모장", "입력 안녕하세요", 0),
    ("메모장 띄우고 안녕하세요라고 써줘", "", "앱 메모장", "입력 안녕하세요", 0),
    ("다운로드 폴더 열어서 최근 파일 보여줘", "", "폴더 다운로드", "", 1),
    ("그리고 이제 메모장 좀 열어줘", "", "앱 메모장", "", 0),
    ("음 일단 크롬으로 바꿔줘", "", "창 크롬", "", 0),
    ("스크롤 내려", "", "스크롤 down", "", 0),
    ("아래로 스크롤 내려줘", "", "", "", 1),
    ("유튜브 들어가 가지고 스크롤 내려", "", "사이트 유튜브|스크롤 down", "", 0),
    ("구글 사이트에 접속해서 날씨 찾아줘", "", "사이트 구글", "", 1),
    ("네이버로 가서 뉴스 읽어줘", "", "사이트 네이버", "", 1),
    ("깃허브로 이동한 뒤에 알림 확인해줘", "", "사이트 깃허브", "", 1),
    ("로그인 눌러줘", "로그인", "", "누름 로그인", 0),
    ("로그인 버튼 좀 눌러줘", "로그인", "", "누름 로그인", 0),
    ("로그인 버튼을 클릭해 줘", "로그인", "", "누름 로그인", 0),
    ("로 그인 눌러줘", "로그인", "", "누름 로그인", 0),
    ("로그인 누른 다음에 약관 읽어줘", "로그인", "누름 로그인", "", 1),
    ("설정 누르고 소리 눌러줘", "설정|소리", "누름 설정", "누름 소리", 0),
    ("설정 탭 선택해줘", "설정", "", "누름 설정", 0),
    ("새 글 눌러줘", "새 글", "", "누름 새 글", 0),
    ("받은편지함에 들어가줘", "받은편지함", "", "누름 받은편지함", 0),
    ("이메일 앱 열어줘", "", "사이트 이메일", "", 0),
    # not to be done
    ("로그인 누르지 마", "로그인", "", "", None),
    ("로그인 누르지 말고 회원가입 눌러줘", "로그인|회원가입", "", "누름 회원가입", 0),
    ("저장 말고 취소 눌러", "저장|취소", "", "누름 취소", 0),
    ("저장 버튼 말고 취소 눌러줘", "저장|취소", "", "누름 취소", 0),
    ("크롬 열지 마", "", "", "", None),
    ("크롬 열지 말고 메모장 열어줘", "", "앱 메모장", "", 0),
    ("크롬 말고 메모장 열어줘", "", "앱 메모장", "", 0),
    ("메일 보내지 마", "보내기", "", "", None),
    ("이메일 열어 봤어?", "", "사이트 이메일", "", None),  # open for a moment; taken back at the end
    ("크롬 열고 싶은데 어떻게 해?", "", "앱 크롬", "", None),
    ("크롬 열어도 돼?", "", "", "", None),
    ("어제 크롬 열어 봤는데 안 되더라", "", "", "", None),
    ("짜장면 시켜줘", "", "", "", 1),
    ("그거 눌러줘", "로그인", "", "", 1),
    ("이메일 눌러야 하나?", "이메일", "", "", None),
    ("로그인 눌러도 되나?", "로그인", "", "", None),
    ("로그인이 안 눌러져", "로그인", "", "", None),
    # not certain, so not early
    ("확인 눌러줘", "확인|확인", "", "", 1),
    ("없는버튼 눌러줘", "로그인", "", "", 1),
    ("로그 눌러줘", "로그인|로그아웃", "", "", 1),
    ("메일 보내고 크롬 열어줘", "", "", "", 1),
    ("엄마한테 크롬 열라고 문자 보내줘", "", "", "", 1),
    ("크롬 열어줘라고 써줘", "", "", None, None),
    ("파일 찾아서 메모장 열어줘", "", "", "", 1),
    # never early: it cannot be taken back, or it writes
    ("보내기 눌러줘", "보내기", "", "누름 보내기", 0),
    ("삭제 버튼 눌러줘", "삭제", "", "누름 삭제", 0),
    ("결제하기 눌러줘", "결제하기", "", "누름 결제하기", 0),
    ("구매하기 클릭해줘", "구매하기", "", "누름 구매하기", 0),
    ("게시 눌러줘", "게시", "", "누름 게시", 0),
    ("제출 누르고 창 닫아줘", "제출", "", None, None),  # since 2.7.2 a window is closed here too; 제출 itself still asks
    ("송금 눌러줘", "송금", "", "", 0),  # since 2.7 the user's own (bank_presses)
    ("확인 눌러줘", "확인", "", "누름 확인", 0),
    ("안녕하세요라고 써줘", "", "", "입력 안녕하세요", 0),
    ("메일 보내줘", "보내기", "", "", 1),
    ("파일 삭제해줘", "삭제", "", "", 1),
    ("노트북 주문해줘", "주문하기", "", "", 1),
]


@pytest.mark.parametrize("said,screen,early,late,claude", SAID, ids=[s[0] for s in SAID])
def test_what_is_done_while_it_is_said(talk, said, screen, early, late, claude):
    names = [E(n, rect=(i * 100, 0, i * 100 + 90, 30)) for i, n in enumerate(screen.split("|")) if n]
    t = talk(*names)
    done, after = t.say(said)
    assert done == [x for x in early.split("|") if x]
    if late is not None:
        assert after == [x for x in late.split("|") if x]
    if claude is not None:
        assert len(t.to_claude) == claude


APPS = ["크롬", "메모장", "계산기", "탐색기"]
OPENS = ["{} 열어줘", "{} 켜줘", "{} 실행해줘", "{} 들어가줘", "{} 열어서 도와줘", "{} 좀 켜고 기다려줘", "{}에 들어간 후에 알려줘", "이제 {} 띄워줘"]
NOT = ["{} 열지 마", "{} 켜지 말고 기다려", "{}에 들어가지 마", "{} 실행하면 안 돼", "{} 열지 말아줘", "{}에서 뭐 했더라", "{} 닫아줘"]


@pytest.mark.parametrize("app", APPS)
def test_every_way_to_say_it_and_not_to(talk, app):
    t = talk()
    if t.t.apps.find(app) is None:
        pytest.skip("not an everyday name")
    for way in OPENS:
        assert t.say(way.format(app))[0] == [f"앱 {app}"], way
    for way in NOT:
        assert t.say(way.format(app))[0] == [], way


@pytest.mark.parametrize("name", ["보내기", "전송", "삭제", "결제하기", "주문하기", "Send", "Delete", "Buy now", "휴지통 비우기", "게시하기"])
def test_what_cannot_be_taken_back_waits_for_the_card(talk, name):
    t = talk(E(name), approve=False)
    early, after = t.say(f"{name} 눌러줘")
    assert early == after == [] and t.t.uia.invoked == []
    assert t.t.rt.overlay.confirms  # asked as before, once the sentence was over


def test_another_final_sentence_takes_it_back(talk):
    t = talk()
    back = []
    t.b.ahead._way_back = lambda sort, before: lambda: back.append(sort) or True
    early, after = t.say("크롬 열어 줘", final="계산기 열어 줘")
    assert early == ["앱 크롬"] and back == ["app"] and after == ["앱 계산기"]
    early, after = t.say("크롬 열어 아니 메모장 열어줘")
    assert early == ["앱 크롬"] and back == ["app", "app"] and after == ["앱 메모장"]
    early, after = t.say("크롬 열어줘 아니 메모장 열어줘")
    assert early == ["앱 크롬"] and back == ["app"] * 3 and after == ["앱 메모장"]
    early, after = t.say("크롬 열어줘", final="크롬 열지 마")
    assert back == ["app"] * 4 and after == [] and t.to_claude == []


def test_what_cannot_be_put_back_is_told(talk):
    t = talk(E("로그인"))
    t.say("로그인 누르고 조금 기다려줘", final="회원가입 화면 설명해줘")
    assert "done too early by Triple, not wanted by the user: 로그인 누름" in t.to_claude[0]


def test_a_button_waits_for_the_word_that_turns_it(talk):
    t = talk(E("로그인"))
    waits = []

    def sleep(s):
        waits.append(s)
        t.b.ahead.now.text = "로그인 누르지 말고 기다려"

    t.b.ahead._sleep = sleep
    t.b.on_start()
    t.b.on_partial_text("로그인 누르고 기다")
    assert waits == [] and t.did == []
    t.b.on_partial_text("로그인 누르고 기다려")
    assert waits == [pytest.approx(0.3, abs=0.05)] and t.did == []


def test_the_word_after_a_button_is_heard_twice(talk):
    """"아니다" was written down as another word while it was being said (measured on Windows with the real ears, 2.8.0)."""
    t = talk(E("이전"))
    t.b.on_start()
    for heard in ("이전 누르고", "이전 누르고, 안이", "이전 누르고, 아니다 취소"):
        t.b.on_partial_text(heard)
    assert t.did == []
    t.b._decide("이전 누르고, 아니다 취소해 줘", called_already=False)
    assert t.did == []


def test_a_preview_only_shows(talk):
    t = talk(E("로그인"), mode="dry", live=False)
    early, after = t.say("로그인 눌러줘")
    assert early == after == [] and t.t.uia.invoked == [] and len(t.to_claude) == 1


def test_names_that_take_too_long_are_left_out(talk):
    t = talk(E("로그인"))
    now, real = [0.0], t.t.uia.elements_in_foreground

    def slow(*a, **k):
        now[0] += 5
        return real()

    t.b.ahead._clock, t.t.uia.elements_in_foreground = lambda: now[0], slow
    early, after = t.say("로그인 눌러줘")
    assert early == [] and after == ["누름 로그인"]  # as it always was


def test_switched_off_everything_waits_for_the_end(talk):
    t = talk(E("로그인"))
    t.b.cfg = t.b.cfg.with_overrides(early_actions=False, spoken_click=False)
    assert t.say("크롬 열어줘") == ([], ["앱 크롬"])
    assert t.say("로그인 눌러줘") == ([], ["누름 로그인"])


def test_the_end_waits_for_what_is_being_done(reflex):  # noqa: F811
    r, t, _, _ = reflex()
    t.settle = lambda: None

    def slow(name):
        time.sleep(0.3)
        return f"opened {name}: '' is in front"

    t.open_app = slow
    a = Ahead(r, Config)
    now = a.begin()
    a.words("크롬 열어줘")
    time.sleep(0.1)
    out = a.finish(now, "크롬 열어줘")
    assert out.labels == ["크롬 열기"] and out.rest == ""


def test_pieces_are_cut_at_their_verbs():
    said = [(p.kind, p.what) for p in pieces("크롬 켜고 유튜브로 가서 스크롤 내려줘")]
    assert said == [("open", "크롬"), ("open", "유튜브로"), ("move", "스크롤")]
    assert pieces("로그인 눌러줘 취소") == [] and pieces("메일 보내지 마") == []


def test_held_hands_wait_and_go_on(tmp_path):
    from triple.runtime import hands_held, hold_hands

    p = tmp_path / "r.json"
    assert not hands_held(p)
    hold_hands(True, p)
    assert hands_held(p)
    hold_hands(False, p)
    assert not hands_held(p)


def test_the_voice_program_does_it_too(reflex):  # noqa: F811
    from test_voice import make_loop

    from triple.latency import Latency

    r, t, _, _ = reflex()
    t.settle, lines = (lambda: None), []
    lp, *_ = make_loop()
    lp.live, lp.instant, lp.latency = True, r, Latency(out=lines.append)
    lp.ahead = Ahead(r, Config, run_async=lambda fn: fn(), sleep=lambda s: None, on_done=lp.did_early)
    asked = []
    lp._turn = lambda text, with_screen=True: asked.append(text)
    lp.on_live_start()
    lp.on_partial_text("트리플 메모장 열어서")
    assert t.opened == ["메모장"]
    lp.latency.start()
    lp.latency.mark("words")
    lp._decide_live("트리플 메모장 열어서 오늘 할 일 정리해줘", None, lp._said)
    assert t.opened == ["메모장"] and "only what is left: 오늘 할 일 정리해줘" in asked[0]
    assert asked[0].startswith("메모장 열어서 오늘 할 일 정리해줘\n")
    lp.latency.mark("act")
    assert "먼저 동작" in lines[0] and "글자" in lines[0]
