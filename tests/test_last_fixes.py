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
