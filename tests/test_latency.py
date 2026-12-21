"""How long each step took, from the end of the user's speech: printed once per request."""
import threading

from triple.claude_session import TextDelta, ToolUse, TurnEnd
from triple.latency import Latency


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_one_line_per_request_from_the_end_of_speech():
    clock, out = Clock(), []
    lat = Latency(clock, out.append)
    lat.start()
    for t, name in [(0.4, "words"), (0.42, "ack"), (1.5, "voice"), (1.2, "work"), (2.9, "act")]:
        clock.t = 100 + t
        lat.mark(name)
    assert out == ["[지연] 말 끝부터 · 글자 0.40s · 네 0.42s · 첫마디 1.50s · 작업 시작 1.20s · 첫 동작 2.90s"]
    lat.mark("act")  # nothing more until the next request
    assert len(out) == 1


def test_chat_without_work_settles_and_marks_count_once():
    clock, out = Clock(), []
    lat = Latency(clock, out.append)
    lat.start()
    clock.t = 101.0
    lat.mark("voice")
    clock.t = 102.0
    lat.mark("voice")
    lat.mark("settled")
    assert out == ["[지연] 말 끝부터 · 첫마디 1.00s"]


def test_marks_before_any_start_are_ignored_and_an_unfinished_request_is_printed_by_the_next():
    clock, out = Clock(), []
    lat = Latency(clock, out.append)
    lat.mark("voice")
    assert out == []
    lat.start()
    clock.t = 100.5
    lat.mark("words")
    lat.start()
    assert out == ["[지연] 말 끝부터 · 글자 0.50s"]


def test_the_conductor_marks_its_steps():
    from tests.test_duplex import Session, conductor, wait

    talker = Session([[TextDelta("<<DO: 메모장 열기>>\n메모장 열게요."), TurnEnd(True, "")]])
    worker = Session([[ToolUse("mcp__triple__click"), TurnEnd(True, "열었어요.")]])
    c, _, _ = conductor(talker, worker)
    marks = []
    c.mark = marks.append
    c.hear("메모장 열어줘")
    assert wait(lambda: "act" in marks)
    assert marks.index("work") < marks.index("voice")
    talker2 = Session([[TextDelta("저는 트리플이에요."), TurnEnd(True, "")]])
    c2, _, _ = conductor(talker2, Session())
    marks2 = []
    c2.mark = marks2.append
    c2.hear("넌 누구야")
    assert marks2 == ["voice", "settled"]


def test_the_voice_loop_marks_words_and_the_acknowledgement():
    from triple.config import Config
    from triple.guard import Guard
    from triple.voice import VoiceLoop
    from tests.test_duplex import Pill, Session, Speech

    class Words:
        def transcribe(self, audio):
            return "트리플 메모장 열어줘"

    loop = VoiceLoop(Config(), Session(), None, Words(), Speech(), Pill(), Guard(), run_async=lambda fn: fn())
    names = []
    loop.latency = type("L", (), {"start": lambda self: names.append("start"),
                                  "mark": lambda self, n: names.append(n)})()
    loop.conductor = type("C", (), {"busy": False, "hear": lambda self, t: None, "stop_all": lambda self: None})()
    loop.on_live_utterance(b"\0" * 32000)
    assert wait_for(lambda: "ack" in names)
    assert names[:3] == ["start", "words", "ack"]


def wait_for(pred, timeout=2):
    import time

    end = time.monotonic() + timeout
    while not pred() and time.monotonic() < end:
        time.sleep(0.01)
    return pred()
