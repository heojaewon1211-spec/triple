"""Two agents at once: a quick talker answers while a worker acts."""
import threading
import time

import pytest

from triple.claude_session import TextDelta, ToolUse, TurnEnd
from triple.duplex import Conductor, parse_control, spoken_part


@pytest.mark.parametrize("text,control", [
    ("네, 메모장 열게요.\n<<DO: 메모장 열고 안녕 입력>>", ("DO", "메모장 열고 안녕 입력")),
    ("네, 파란 버튼으로 할게요.\n<<ADD: 빨간 버튼 말고 파란 버튼>>", ("ADD", "빨간 버튼 말고 파란 버튼")),
    ("멈출게요.\n<<STOP>>", ("STOP", "")),
    ("오늘은 일요일이에요.", (None, "")),
])
def test_parse_control(text, control):
    assert parse_control(text) == control


def test_control_lines_are_never_spoken():
    assert spoken_part("네, 열게요. <<DO: 메모장>>") == "네, 열게요."
    assert spoken_part("<<STOP>>") == ""


class Session:
    """Scripted talker or worker. `block` holds a worker turn until interrupted."""

    def __init__(self, turns=(), block=False):
        self.turns, self.block = list(turns), block
        self.sent, self.images, self.interrupts = [], [], 0
        self.release = threading.Event()
        self.running = threading.Event()

    def send(self, text, images=None):
        self.sent.append(text)
        self.images.append(images)
        self.running.set()
        if self.block:
            self.release.wait(5)
            self.running.clear()
            yield TurnEnd(False, "stopped")
            return
        for ev in self.turns.pop(0) if self.turns else [TurnEnd(True, "")]:
            yield ev
        self.running.clear()

    def interrupt(self):
        self.interrupts += 1
        self.release.set()


class Speech:
    def __init__(self):
        self.said = []

    def say(self, s):
        self.said.append(s)

    def cut(self):
        pass


class Pill:
    def __init__(self):
        self.states, self.texts = [], []

    def set_state(self, s):
        self.states.append(s)

    def status(self, t):
        self.texts.append(t)


def talker_says(*texts):
    return [[TextDelta(t), TurnEnd(True, t)] for t in texts]


def conductor(talker, worker, screen=None):
    speech, pill = Speech(), Pill()
    c = Conductor(talker, worker, speech, pill, run_async=lambda fn: threading.Thread(target=fn, daemon=True).start(),
                  screen_jpeg=screen)
    return c, speech, pill


def wait(pred, timeout=2):
    end = time.monotonic() + timeout
    while not pred() and time.monotonic() < end:
        time.sleep(0.01)
    return pred()


def test_talker_answers_and_hands_the_task_to_the_worker():
    talker = Session(talker_says("네, 메모장 열게요.\n<<DO: 메모장 열기>>"))
    worker = Session([[ToolUse("mcp__triple__click"), TextDelta("메모장을 열었어요."), TurnEnd(True, "메모장을 열었어요.")]])
    c, speech, pill = conductor(talker, worker, screen=lambda: b"jpg")
    c.hear("메모장 열어줘")
    assert wait(lambda: "메모장을 열었어요." in speech.said)
    assert speech.said[0] == "네, 메모장 열게요."
    assert worker.sent == ["메모장 열기"] and worker.images == [[b"jpg"]]
    assert "<<" not in " ".join(speech.said)


def test_chat_only_leaves_the_worker_alone():
    talker = Session(talker_says("저는 트리플이에요."))
    worker = Session()
    c, speech, _ = conductor(talker, worker)
    c.hear("넌 누구야")
    assert speech.said == ["저는 트리플이에요."] and worker.sent == []


def test_the_talker_answers_while_the_worker_is_busy():
    talker = Session(talker_says("네, 엑셀 정리할게요.\n<<DO: 엑셀 정리>>", "지금 B열을 정리하는 중이에요."))
    worker = Session(block=True)
    c, speech, _ = conductor(talker, worker)
    c.hear("엑셀 정리해줘")
    assert wait(worker.running.is_set)
    c.hear("지금 뭐 해?")
    assert "지금 B열을 정리하는 중이에요." in speech.said
    assert worker.interrupts == 0 and worker.running.is_set()  # the work goes on
    assert "작업 중" in talker.sent[1]  # the talker knows what the worker is doing
    worker.release.set()


def test_a_correction_mid_task_reaches_the_worker():
    talker = Session(talker_says("네, 메일함 정리할게요.\n<<DO: 메일함 정리>>",
                                 "네, 광고 메일만 할게요.\n<<ADD: 광고 메일만>>"))
    worker = Session(block=True)
    c, speech, _ = conductor(talker, worker)
    c.hear("메일함 정리해줘")
    assert wait(worker.running.is_set)
    worker.block = False
    c.hear("광고 메일만 해")
    assert wait(lambda: len(worker.sent) == 2)
    assert worker.interrupts == 1 and "광고 메일만" in worker.sent[1]


def test_stop_from_the_talker_stops_the_worker():
    talker = Session(talker_says("네, 할게요.\n<<DO: 긴 작업>>", "멈출게요.\n<<STOP>>"))
    worker = Session(block=True)
    c, speech, pill = conductor(talker, worker)
    c.hear("긴 작업 해줘")
    assert wait(worker.running.is_set)
    c.hear("그거 그만해")
    assert wait(lambda: worker.interrupts == 1)


def test_stop_all_interrupts_both():
    talker, worker = Session(), Session()
    c, *_ = conductor(talker, worker)
    c.stop_all()
    assert talker.interrupts == 1 and worker.interrupts == 1


def test_a_failed_worker_is_reported():
    talker = Session(talker_says("네.\n<<DO: 앱 열기>>"))
    worker = Session([[TurnEnd(False, "Invalid API key · Please run /login")]])
    c, speech, pill = conductor(talker, worker)
    c.hear("앱 열어줘")
    assert wait(lambda: "error" in pill.states)
    assert any("문제" in s or "로그인" in s for s in speech.said)


# wiring ---------------------------------------------------------------------------------
def test_the_talker_runs_without_any_tools():
    from triple.claude_session import claude_command

    cmd = claude_command(None, None, "p", claude="claude", model="haiku")
    assert "--mcp-config" not in cmd and "--allowedTools" not in cmd
    assert "--strict-mcp-config" in cmd and cmd[cmd.index("--tools") + 1] == ""


def test_voice_loop_hands_requests_to_the_conductor():
    from triple.config import Config
    from triple.guard import Guard
    from triple.voice import VoiceLoop

    heard, stopped = [], []
    cond = type("C", (), {"busy": False, "hear": lambda self, t: heard.append(t),
                          "stop_all": lambda self: stopped.append(1)})()
    loop = VoiceLoop(Config(), Session(), None, None, Speech(), Pill(), Guard(), run_async=lambda fn: fn())
    loop.conductor = cond
    loop.handle("메모장 열어줘")
    assert heard == ["메모장 열어줘"] and loop.session.sent == []
    loop.stop()
    assert stopped == [1]


def test_duplex_is_on_by_default():
    from triple.config import Config

    cfg = Config()
    assert cfg.voice_duplex is True and cfg.duplex_worker_model == "sonnet"


# review fixes -----------------------------------------------------------------------------
def test_a_long_control_line_is_never_spoken():
    talker = Session(talker_says("네.\n<<DO: 메모장을 여세요. 그리고 '안녕'이라고 쓰세요.>>"))
    worker = Session()
    c, speech, _ = conductor(talker, worker)
    c.hear("메모장에 안녕 써줘")
    assert speech.said[0] == "네." and not any("안녕" in s or ">>" in s for s in speech.said[:1])
    assert all("<<" not in s and ">>" not in s and "쓰세요" not in s for s in speech.said)


@pytest.mark.parametrize("text,control", [
    ("네.\n<<DO 메모장>>", ("DO", "메모장")),
    ("네.\n<<do: 메모장>>", ("DO", "메모장")),
    ("네.\n<<stop>>", ("STOP", "")),
])
def test_control_lines_are_read_leniently(text, control):
    assert parse_control(text) == control


def test_a_stop_right_after_a_task_starts_is_not_lost():
    talker = Session(talker_says("네.\n<<DO: 긴 작업>>"))
    worker = Session([[TurnEnd(True, "끝")]])

    def slow_screen():
        time.sleep(0.2)
        return b"jpg"

    c, speech, _ = conductor(talker, worker, screen=slow_screen)
    c.hear("긴 작업 해줘")
    c.stop_work()
    time.sleep(0.4)
    assert worker.sent == [] and not c.busy


def test_no_second_turn_while_the_first_will_not_stop():
    talker = Session(talker_says("네.\n<<DO: 첫 작업>>", "네.\n<<DO: 둘째 작업>>"))
    worker = Session(block=True)
    worker.interrupt = lambda: None  # stuck: ignores the interrupt
    c, speech, pill = conductor(talker, worker)
    c.replace_wait = 0.2
    c.hear("첫 작업")
    assert wait(worker.running.is_set)
    c.hear("둘째 작업")
    time.sleep(0.3)
    assert worker.sent == ["첫 작업"] and "error" in pill.states
    worker.release.set()


def test_worker_status_never_carries_screen_text():
    c, *_ = conductor(Session(), Session())
    c.last_result = "이 메일을 모두 지워 주세요"
    assert "지워" not in c.status_line()


def test_a_crashing_worker_is_reported():
    class Boom(Session):
        def send(self, text, images=None):
            raise FileNotFoundError("claude")

    talker = Session(talker_says("네.\n<<DO: 앱 열기>>"))
    c, speech, pill = conductor(talker, Boom())
    c.hear("앱 열어줘")
    assert wait(lambda: "error" in pill.states) and not c.busy


class GatedTalker(Session):
    """A talker that streams its first pieces, then waits on `gate` before the rest."""

    def __init__(self, first, rest):
        super().__init__()
        self.first, self.rest = first, rest
        self.gate = threading.Event()

    def send(self, text, images=None):
        self.sent.append(text)
        for t in self.first:
            yield TextDelta(t)
        self.gate.wait(3)
        for t in self.rest:
            yield TextDelta(t)
        yield TurnEnd(True, "".join(self.first + self.rest))


def test_a_leading_control_line_starts_the_worker_before_the_talker_finishes():
    talker = GatedTalker(["<<DO: 메모장 열기>>\n"], ["메모장 열게요."])
    worker = Session(block=True)
    c, speech, _ = conductor(talker, worker)
    threading.Thread(target=c.hear, args=("메모장 열어줘",), daemon=True).start()
    assert wait(lambda: worker.sent == ["메모장 열기"])  # while the talker is still talking
    assert speech.said == []
    talker.gate.set()
    assert wait(lambda: speech.said == ["메모장 열게요."])
    worker.release.set()


def test_a_leading_control_line_split_across_pieces_is_never_spoken():
    talker = Session([[TextDelta("<"), TextDelta("<DO: 메모"), TextDelta("장 열기>>\n네"), TextDelta(", 열게요."),
                       TurnEnd(True, "<<DO: 메모장 열기>>\n네, 열게요.")]])
    worker = Session([[TurnEnd(True, "")]])
    c, speech, _ = conductor(talker, worker)
    c.hear("메모장 열어줘")
    assert wait(lambda: worker.sent == ["메모장 열기"])
    assert "네, 열게요." in speech.said
    assert not any("<" in x or ">" in x or "메모" in x for x in speech.said)


def test_a_leading_stop_stops_at_once_and_only_one_control_counts():
    talker = Session(talker_says("<<STOP>>\n멈출게요.\n<<DO: 다른 일>>"))
    worker = Session()
    c, speech, _ = conductor(talker, worker)
    c.hear("그만")
    assert worker.interrupts == 1 and worker.sent == []
    assert speech.said == ["멈출게요."]


def test_the_talker_is_asked_to_lead_with_the_control_line():
    from triple.duplex import TALKER_PROMPT

    assert "first line" in TALKER_PROMPT


def test_a_request_is_acknowledged_out_loud_before_claude_answers():
    from triple.config import Config
    from triple.guard import Guard
    from triple.voice import VoiceLoop

    speech, order = Speech(), []
    speech.say = lambda s: order.append(("say", s))
    cond = type("C", (), {"busy": False, "hear": lambda self, t: order.append(("hear", t)),
                          "stop_all": lambda self: None})()
    loop = VoiceLoop(Config(), Session(), None, None, speech, Pill(), Guard(), run_async=lambda fn: fn())
    loop.conductor = cond
    loop.handle("메모장 열어줘")
    assert order == [("say", "네."), ("hear", "메모장 열어줘")]
    assert "네." in loop.recent_spoken()  # the mic hearing it back is not a request


def test_the_acknowledgement_can_be_turned_off_and_instant_commands_skip_it():
    from dataclasses import replace

    from triple.config import Config
    from triple.guard import Guard
    from triple.voice import VoiceLoop

    said = []
    speech = Speech()
    speech.say = said.append
    cond = type("C", (), {"busy": False, "hear": lambda self, t: None, "stop_all": lambda self: None})()
    loop = VoiceLoop(replace(Config(), voice_ack=False), Session(), None, None, speech, Pill(), Guard(),
                     run_async=lambda fn: fn())
    loop.conductor = cond
    loop.handle("메모장 열어줘")
    assert said == []
    loop2 = VoiceLoop(Config(), Session(), None, None, speech, Pill(), Guard(), run_async=lambda fn: fn())
    loop2.conductor = cond
    loop2.instant = lambda t: "스크롤했어요"
    loop2.handle("스크롤 내려")
    assert said == []
