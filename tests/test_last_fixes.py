"""The last open issues: COM per thread, password look-alikes, error echo, backlog, first syllable."""
import array
import threading
import time
from types import SimpleNamespace as NS

from triple.hearing import Recorder
from triple.live import OneAtATime
from triple.uia import Element, WindowsUIA, looks_like_password


def test_every_ui_automation_call_runs_with_com_ready_on_its_thread():
    entered = []

    class Init:
        def __enter__(self):
            entered.append(threading.get_ident())

        def __exit__(self, *a):
            return False

    class Auto:
        UIAutomationInitializerInThread = Init

        @staticmethod
        def GetForegroundControl():
            return NS(GetTopLevelControl=lambda: None, BoundingRectangle=NS(left=0, top=0, right=9, bottom=9),
                      ProcessId=1)

    uia = WindowsUIA(auto=Auto)
    uia._process_path = lambda pid: "C:/x/app.exe"
    t = threading.Thread(target=uia.foreground_app)
    t.start()
    t.join()
    assert entered == [t.ident]


def test_password_look_alikes_are_masked():
    assert looks_like_password(Element("비밀번호", "Edit", (0, 0, 1, 1)))
    assert looks_like_password(Element("Password", "Edit", (0, 0, 1, 1)))
    assert looks_like_password(Element("PIN 입력", "Edit", (0, 0, 1, 1)))
    assert looks_like_password(Element("x", "Edit", (0, 0, 1, 1), True))
    assert not looks_like_password(Element("검색", "Edit", (0, 0, 1, 1)))
    assert not looks_like_password(Element("비밀번호 찾기", "Hyperlink", (0, 0, 1, 1)))


def test_only_the_newest_utterance_waits_while_one_is_transcribed():
    ran, gate = [], threading.Event()
    runner = OneAtATime(lambda fn: threading.Thread(target=fn, daemon=True).start())

    def job(name, block=False):
        def run():
            ran.append(name)
            if block:
                gate.wait(2)
        return run

    runner.submit(job("first", block=True))
    time.sleep(0.05)
    runner.submit(job("second"))
    runner.submit(job("third"))
    gate.set()
    time.sleep(0.2)
    assert ran == ["first", "third"]


class Stream:
    def __init__(self, cb):
        self.cb, self.closed, self.started = cb, False, False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        self.closed = True


def pcm(n):
    return array.array("h", [1000] * n).tobytes()


def test_an_open_microphone_keeps_the_moment_before_the_key():
    streams = []
    rec = Recorder(stream_factory=lambda cb: streams.append(Stream(cb)) or streams[-1], keep_open=True, pre_ms=300)
    rec.open()
    streams[0].cb(pcm(16000), 16000, None, None)  # one second before the key: only 300 ms is kept
    rec.start()
    streams[0].cb(pcm(8000), 8000, None, None)
    audio, seconds = rec.stop()
    assert abs(seconds - 0.8) < 0.05 and not streams[0].closed and len(streams) == 1
    rec.start()  # the next press uses the same stream
    assert len(streams) == 1
    rec.close()
    assert streams[0].closed


def test_error_messages_are_not_heard_back_as_requests():
    from test_voice import make_loop

    loop, *_ = make_loop()
    loop._fail("boom")
    assert any("문제가 생겼어요" in s for s in loop.recent_spoken())


# final review fixes ---------------------------------------------------------------------------
import pytest  # noqa: E402


def test_one_failing_transcription_does_not_stop_the_next():
    ran = []
    runner = OneAtATime(lambda fn: fn())

    def boom():
        raise RuntimeError("whisper failed")

    runner.submit(boom)
    runner.submit(lambda: ran.append("next"))
    assert ran == ["next"]


@pytest.mark.parametrize("name,kind,expected", [
    ("Shipping address", "Edit", False), ("Typing test", "Edit", False), ("Opinion", "Edit", False),
    ("Pinterest", "Edit", False), ("암호화폐 지갑 이름", "Edit", False), ("PIN", "Document", False),
    ("패스워드", "Edit", True), ("비번", "Edit", True), ("PW", "Edit", True), ("CVC", "Edit", True),
    ("PIN 번호", "Edit", True), ("Password", "Edit", True), ("暗証番号", "Edit", False),
])
def test_password_labels(name, kind, expected):
    assert looks_like_password(Element(name, kind, (0, 0, 1, 1))) is expected


def test_type_into_refuses_a_field_labelled_password(tmp_path):
    from test_review_fixes import UIA, tools

    uia = UIA([Element("Password", "Edit", (0, 0, 50, 10))])
    t, *_ = tools(tmp_path, live=True, uia=uia)
    assert "password" in t.type_into("Password", "x").lower() and uia.values == []


def test_stop_is_not_held_behind_a_running_request():
    from triple.claude_session import TurnEnd
    from test_voice import live_loop

    release, decided = threading.Event(), []
    loop, session, speech, pill, clock = live_loop("트리플 긴 일 해줘")

    class Slow:
        def send(self, text, images=None):
            release.wait(2)
            yield TurnEnd(True, "")

        def interrupt(self):
            decided.append("interrupt")
            release.set()

    loop.session = Slow()
    loop._run_async = lambda fn: threading.Thread(target=fn, daemon=True).start()
    loop.on_live_utterance(b"x")  # a long request starts
    time.sleep(0.1)
    loop.transcriber.text = "멈춰"
    loop.on_live_utterance(b"x")
    time.sleep(0.3)
    assert decided == ["interrupt"]  # the stop got through while the request was still running
    release.set()


def test_the_microphone_opens_once_even_when_pressed_while_opening():
    streams = []

    def slow_factory(cb):
        time.sleep(0.1)
        streams.append(Stream(cb))
        return streams[-1]

    rec = Recorder(stream_factory=slow_factory, keep_open=True)
    t = threading.Thread(target=rec.open)
    t.start()
    rec.start()
    t.join()
    assert len(streams) == 1


def test_a_failed_start_leaves_nothing_collecting():
    def broken(cb):
        raise OSError("no device")

    rec = Recorder(stream_factory=broken, keep_open=True)
    with pytest.raises(OSError):
        rec.start()
    assert rec._collecting is False


def test_boxes_bigger_than_the_screen_start_at_its_edge():
    from triple.overlay import keep_inside

    assert keep_inside(100, 100, 3000, 50, 1920, 1080) == (0, 100)
