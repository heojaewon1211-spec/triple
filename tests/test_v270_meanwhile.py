"""2.7, part 2: talking while Triple works, the list of a long task, what came to the front."""
import threading
import time

import pytest
from test_app import Session, make, until_ended  # noqa: F401
from test_fast_paths import E, desk  # noqa: F401

from triple.claude_session import TextDelta, ToolDone, ToolUse, TurnEnd
from triple.meanwhile import how_far, kind_of
from triple.plan import Plan
from triple.runtime import hands_held, hands_paused, pause_hands


@pytest.mark.parametrize("kind, said", [
    ("hold", "잠깐|잠깐만|잠깐만요|잠시만 기다려줘|기다려|트리플, 잠깐만|wait"), ("go on", "이어서|이어서 해줘|계속해|계속 해 줘|이제 계속하자|continue"),
    ("stop", "그만|그만해|이제 그만|멈춰|취소해줘|stop"),
    ("status", "지금 뭐 해?|뭐해|뭐하고 있어?|지금 뭐 하는 중이야?|어디까지 했어?|얼마나 남았어?|다 됐어?|아직 멀었어?|진행 상황 알려줘|몇 단계 남았어?"
               "|무슨 일 하고 있어?|지금 어디까지 됐어|거의 다 됐나요?|아직 하고 있어?|뭘 하고 있니|트리플 뭐 해|현재 뭐 하고 있어요?|끝났어?|어디까지 진행됐어?|상태 어때?"),
    ("nod", "응|네|좋아|오케이|ㅇㅇ|그래 좋아|고마워|알겠어"),
    ("change", "아니 파란색으로|그거 말고 두 번째 거|크롬 말고 엣지로|아니야 저장하지 마"),
    ("", "메모장 열어줘|이 표에서 뭐가 제일 커?|날씨 알려줘|다음 주 일정 정리해줘|계속 재생되는 노래 꺼줘|그만두는 메일 써줘|잠깐 쉬는 시간 타이머 맞춰줘|뭐 먹을까?|네이버 들어가줘"),
])
def test_what_is_meant(kind, said):
    assert {s: kind_of(s) for s in said.split("|")} == dict.fromkeys(said.split("|"), kind)


class Working(Session):
    """Claude in the middle of a task until it is let go."""
    def __init__(self, first, *more):
        super().__init__([[], *more])
        self.first, self.go = first, threading.Event()

    def send(self, text, pictures=None, still_wanted=lambda: True):
        if self.first is None:
            yield from super().send(text, pictures, still_wanted)
            return
        self.sent.append(text)
        self.turns.pop(0)
        first, self.first = self.first, None
        yield from first
        while not self.go.is_set() and not self.cut.is_set():
            time.sleep(0.01)
        yield TurnEnd(False, "stopped") if self.cut.is_set() else TurnEnd(True)


FIRST = [ToolUse("mcp__triple__open_app", {"name": "엑셀"}, "1"), ToolDone("1", True, "opened"),
         ToolUse("mcp__triple__press_element", {"text": "합계"}, "2")]


@pytest.fixture
def busy(make):  # noqa: F811
    def start(*more):
        a = make(sessions=[Working(FIRST, *more)])
        a.set_mode(True)
        a.send("엑셀에서 합계 내줘")
        end = time.time() + 5
        while a._speed.get("calls") != 2 and time.time() < end:
            time.sleep(0.01)
        return a, a.sessions[0]
    return start


def _aside(a):
    return [e for e in a.next_events(0.1) if e["type"] == "aside"]


def test_twenty_questions_do_not_break_it_off(busy):
    a, claude = busy()
    asked = ["지금 뭐 해?", "어디까지 했어?", "얼마나 남았어?", "다 됐어?"] * 5
    for q in asked:
        assert a.send(q) == {"waiting": False, "chat": a._running["id"], "meanwhile": True}
    said = _aside(a)
    assert len(said) == 20 and "합계" in said[0]["text"] and "2단계" in said[0]["text"]
    assert not claude.cut.is_set() and len(claude.sent) == 1 and not a._waiting
    claude.go.set()
    assert until_ended(a)[-1]["problem"] == ""


def test_said_aloud_it_is_answered_aloud(busy, monkeypatch):
    a, claude = busy()
    said = []
    monkeypatch.setattr(a, "_say", said.extend)
    a._heard({"event": "heard", "text": "지금 뭐 해?"})
    a._heard({"event": "heard", "text": "응"})
    assert len(said) == 1 and "합계" in said[0] and not claude.cut.is_set()
    claude.go.set()
    until_ended(a)


def test_wait_go_on_and_enough(busy):
    a, claude = busy()
    a.send("잠깐만")
    assert hands_paused(a._mode_path) and hands_held(a._mode_path) and not claude.cut.is_set()
    a.send("지금 뭐 해?")
    assert "멈춰서 기다리고" in _aside(a)[-1]["text"]
    a.send("이어서")
    assert not hands_held(a._mode_path)
    a.send("잠깐")
    a.send("그만")
    assert until_ended(a)[-1]["problem"] == "멈췄어요." and not hands_held(a._mode_path)


def test_other_words_change_what_is_being_done(busy):
    a, claude = busy([TextDelta("네."), TurnEnd(True)])
    a.send("아니 평균으로")
    until_ended(a, 2)
    assert claude.sent[1].startswith("아니 평균으로") and "Said while you were acting" in claude.sent[1]


def test_a_new_request_still_waits_its_turn(busy):
    a, claude = busy([TurnEnd(True)])
    assert a.send("메모장 열어줘")["waiting"]
    claude.go.set()
    until_ended(a, 2)


def test_held_hands_do_nothing_until_they_are_let_go(tmp_path):
    from triple.config import Config
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard
    from triple.runtime import write_mode
    from test_core import FakeScreen, RecordingOverlay
    from test_fast_paths import UIA, Exec

    mode = tmp_path / "runtime.json"
    write_mode("drive", mode)
    ex = Exec()
    t = DirectTools(Config(live=True, action_settle_max_ms=0, action_settle_ms=0), lambda c: Runtime(FakeScreen(), ex, RecordingOverlay(), Guard()),
                    uia=UIA(), mode_file=mode)
    t.claudes = True
    pause_hands(True, mode)
    done = threading.Thread(target=lambda: t.press_key("Tab"), daemon=True)
    done.start()
    time.sleep(0.4)
    assert ex.calls == []
    pause_hands(False, mode)
    done.join(3)
    assert [c[0] for c in ex.calls] == ["key"]


def test_how_far():
    assert how_far([], False) == "이제 막 시작했어요."
    assert how_far(["a", "b"], False, "3개 중 2번째: 메일") == '3개 중 2번째: 메일. 지금 하는 것은 "b"이고, 지금까지 2단계 했어요.'


# the list of a long task --------------------------------------------------------------------------------
PARTS = [{"do": "엑셀에서 합계 보기", "seen_when": "합계 칸에 숫자"}, {"do": "메일 보내기", "seen_when": "보낸 편지함에 있음"},
         {"do": "메모에 적기", "seen_when": "메모에 줄이 있음"}]


def test_parts_are_done_in_order_and_only_when_seen(tmp_path):
    p = Plan(tmp_path / "runtime.json")
    assert "1. 엑셀에서 합계 보기 [to do" in p.make(PARTS) and p.where() == "3개 중 1번째: 엑셀에서 합계 보기"
    assert p.done(2, "보냈음 확인").startswith("Error: part 1") and p.done(1, "").startswith("Error: say")
    assert "합계 = 12000" in p.done(1, "A9에 12000", {"합계": "12000"})
    assert p.where().startswith("3개 중 2번째") and Plan(tmp_path / "runtime.json").left()  # on disk
    p.done(2, "보낸 편지함에 있음"), p.done(3, "줄이 있음")
    assert not p.left() and p.where() == ""


def test_short_tasks_and_secrets_have_no_plan(tmp_path):
    p = Plan(tmp_path / "runtime.json")
    assert p.make(PARTS[:1]).startswith("Error") and p.make([{"do": "x"}] * 3).startswith("Error") and not p.path.exists()
    p.make(PARTS)
    assert p.done(1, "봤어요 정말", {"비밀번호": "hunter2!"}).startswith("Error: no passwords")


def test_what_was_sent_is_not_sent_again_by_itself(desk, tmp_path):  # noqa: F811
    t, _, _, ov = desk(E("보내기"))
    t._mode_file = tmp_path / "runtime.json"
    t.is_live = lambda: True
    t.mode = lambda: "drive"
    t.plan().make(PARTS[1:])
    assert t.press_element("보내기").startswith("pressed")
    assert "ALREADY PRESSED in it: 보내기" in t.plan().text()
    t.press_element("보내기")
    assert "이미 한 번 했어요" in ov.confirms[-1][0] and "이미" not in ov.confirms[0][0]


@pytest.mark.parametrize("sent", [False, True])
def test_a_broken_task_goes_on_with_what_is_left(make, sent):  # noqa: F811
    a = make([TextDelta("엑셀 볼게요."), TurnEnd(False, "API Error: Connection error")], [TurnEnd(True)], [TurnEnd(True)])
    real = a._make_session

    def session(*args):
        s = real(*args)
        send = s.send

        def sending(*x, **k):
            if not s.sent:  # Claude's own tool, in its server
                p = Plan(a._mode_path)
                p.make(PARTS), p.done(1, "A9에 12000")
                if sent:
                    p.pressed("보내기")
            yield from send(*x, **k)
        s.send = sending
        return s
    a._make_session = session
    a.send("합계 내서 메일 보내고 메모해줘")
    assert until_ended(a)[-1]["trouble"]
    a.go_on()
    until_ended(a)
    said = a.sessions[0].sent[-1]
    assert "do only what is left" in said and "1. 엑셀에서 합계 보기 [done" in said and ("ALREADY PRESSED" in said) is sent
    a.send("날씨 알려줘")
    until_ended(a)
    assert "plan of the task" not in a.sessions[0].sent[-1] and not Plan(a._mode_path).parts()


# what came to the front ---------------------------------------------------------------------------------
def test_a_small_window_is_told_in_words(desk):  # noqa: F811
    t, uia, _, _ = desk(E("파일을 바꿀까요?", "Text"), E("예"), E("아니요"))
    uia.title = "확인"
    assert t._came_up() == '(In front now: "확인" with 파일을 바꿀까요? (Text); 예 (Button); 아니요 (Button))'
    assert t._came_up() == ""  # told once
    uia.title, uia.elements = "큰 창", [E(str(i)) for i in range(40)]
    assert t._came_up() == '(In front now: "큰 창")'
