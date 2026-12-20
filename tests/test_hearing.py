import array
from types import SimpleNamespace as NS

import pytest

from triple.hearing import HoldHotkey, Recorder, Transcriber, is_stop


def hotkey():
    events = []
    hk = HoldHotkey("<ctrl>+<shift>+<space>", lambda: events.append("down"), lambda: events.append("up"))
    return hk, events


def test_hotkey_fires_once_per_hold():
    hk, ev = hotkey()
    hk.key_down("ctrl_l"); hk.key_down("shift"); hk.key_down("space"); hk.key_down("space")  # key repeat
    assert ev == ["down"]
    hk.key_up("space"); hk.key_up("shift"); hk.key_up("ctrl_l")
    assert ev == ["down", "up"]


def test_partial_combo_does_nothing():
    hk, ev = hotkey()
    hk.key_down("ctrl"); hk.key_down("space"); hk.key_up("space"); hk.key_up("ctrl")
    assert ev == []


def test_release_in_any_order_ends_the_hold():
    hk, ev = hotkey()
    for k in ("shift_r", "ctrl_r", "space"):
        hk.key_down(k)
    hk.key_up("ctrl_r")
    assert ev == ["down", "up"]
    hk.key_down("ctrl_r")  # pressing it again while the others are still held starts a new hold
    assert ev == ["down", "up", "down"]


@pytest.mark.parametrize("text", ["멈춰", "멈춰!", " 그만 ", "중지.", "스톱", "Stop", "그만해"])
def test_stop_words(text):
    assert is_stop(text)


@pytest.mark.parametrize("text", ["멈춰 있는 창 닫아줘", "그만 보고 싶은 영상 꺼줘", "", "메모장 열어줘"])
def test_not_stop_words(text):
    assert not is_stop(text)


class FakeStream:
    def __init__(self, callback):
        self.callback, self.started, self.closed = callback, False, False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        self.closed = True


def pcm(values):
    return array.array("h", values).tobytes()


def test_recorder_collects_audio_and_reports_level():
    streams = []
    rec = Recorder(rate=16000, stream_factory=lambda cb: streams.append(FakeStream(cb)) or streams[-1])
    rec.start()
    assert streams[0].started
    streams[0].callback(pcm([0] * 8000), 8000, None, None)
    assert rec.level == 0.0
    streams[0].callback(pcm([16384, -16384] * 4000), 8000, None, None)
    assert 0.45 < rec.level < 0.55
    audio, seconds = rec.stop()
    assert streams[0].closed and len(audio) == 32000 and seconds == pytest.approx(1.0)


def test_recorder_stop_without_start():
    audio, seconds = Recorder(stream_factory=lambda cb: FakeStream(cb)).stop()
    assert audio == b"" and seconds == 0


class FakeModel:
    loads = 0

    def __init__(self, name):
        FakeModel.loads += 1
        self.name, self.calls = name, []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter([NS(text=" 메모장 "), NS(text="열어줘 ")]), NS(language="ko")


def test_transcriber_joins_segments_and_loads_once():
    FakeModel.loads = 0
    t = Transcriber(model="small", language="ko", factory=FakeModel, to_audio=lambda b: b)
    assert t.transcribe(b"x") == "메모장 열어줘"
    assert t.transcribe(b"y") == "메모장 열어줘"
    assert FakeModel.loads == 1 and t._model.calls[0]["language"] == "ko"


def test_only_the_held_combo_is_kept_from_other_apps():
    hk, _ = hotkey()
    assert not hk.should_suppress("space", True)  # Ctrl+Shift not held: the app gets the space
    hk.key_down("ctrl_l"); hk.key_down("shift")
    assert hk.should_suppress("space", True)      # completes the combo: swallow it
    hk.key_down("space")
    assert hk.should_suppress("space", True)      # auto-repeat while held
    assert hk.should_suppress("space", False)     # and its release
    assert not hk.should_suppress("a", True)
    assert not hk.should_suppress("ctrl", False)  # modifiers always reach the system
