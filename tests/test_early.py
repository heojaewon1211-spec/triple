"""Early end of speech: words are transcribed during the closing pause, and a finished sentence ends at once."""
import threading

import pytest

from tests.test_live import FakeStream, run, sound
from triple.live import EarlyEnd, EnergyVAD, LiveListener, sounds_finished


def kinds(events):
    return [e[0] for e in events]


def test_a_pause_is_announced_before_the_end():
    vad = EnergyVAD(early_ms=240)
    ev = run(vad, (0.001, 600), (0.2, 300), (0.001, 800))
    assert kinds(ev) == ["start", "pause", "end"]
    pause_audio, end_audio = ev[1][1], ev[2][1]
    assert end_audio.startswith(pause_audio) and len(end_audio) > len(pause_audio)


def test_no_pause_events_unless_asked():
    assert kinds(run(EnergyVAD(), (0.001, 600), (0.2, 300), (0.001, 800))) == ["start", "end"]


def test_asked_to_end_during_the_pause_it_ends_on_the_next_frame():
    vad = EnergyVAD(early_ms=240, end_ms=900)
    ev = run(vad, (0.001, 600), (0.2, 300), (0.001, 270))
    assert kinds(ev) == ["start", "pause"]
    vad.request_end(ev[1][2])
    assert kinds(run(vad, (0.001, 60))) == ["end"]


def test_speech_that_resumes_cancels_the_pause_and_a_late_request_is_ignored():
    vad = EnergyVAD(early_ms=240, end_ms=900)
    ev = run(vad, (0.001, 600), (0.2, 300), (0.001, 270))
    seq = ev[1][2]
    ev = run(vad, (0.2, 300))
    assert kinds(ev) == ["resume"]
    vad.request_end(seq)  # the transcription of the old pause came back late
    assert kinds(run(vad, (0.2, 60), (0.001, 120))) == []


@pytest.mark.parametrize("text,done", [
    ("트리플 메모장 열어줘", True),
    ("계산기 켜 주세요.", True),
    ("지금 몇 시야?", True),
    ("이거 뭐니", True),
    ("트리플 메모장 열고", False),
    ("그리고", False),
    ("요", False),
    ("", False),
])
def test_sounds_finished(text, done):
    assert sounds_finished(text) is done


class Vad:
    def __init__(self):
        self.ended = []

    def request_end(self, seq):
        self.ended.append(seq)


def test_early_text_is_reused_and_a_finished_sentence_ends_early():
    calls = []
    vad = Vad()
    early = EarlyEnd(lambda a: calls.append(a) or "메모장 열어줘", vad, run_async=lambda fn: fn())
    early.pause(b"abc", 7)
    assert vad.ended == [7]
    assert early.text_for(b"abc\0\0") == "메모장 열어줘"
    assert calls == [b"abc"]
    assert early.text_for(b"abc\0\0") is None  # used once


def test_an_unfinished_sentence_waits_and_resumed_speech_drops_the_guess():
    vad = Vad()
    early = EarlyEnd(lambda a: "메모장 열고", vad, run_async=lambda fn: fn())
    early.pause(b"abc", 1)
    assert vad.ended == []
    early.resume()
    assert early.text_for(b"abcdef") is None


def test_audio_that_is_not_the_paused_audio_is_never_given_its_text():
    early = EarlyEnd(lambda a: "메모장 열어줘", Vad(), run_async=lambda fn: fn())
    early.pause(b"abc", 1)
    assert early.text_for(b"xyz") is None


def test_a_failed_guess_falls_back_to_the_normal_transcription():
    def boom(a):
        raise RuntimeError("cuda")

    early = EarlyEnd(boom, Vad(), run_async=lambda fn: fn())
    early.pause(b"abc", 1)
    assert early.text_for(b"abc") is None


def test_text_for_waits_for_a_guess_still_running():
    gate = threading.Event()

    def slow(a):
        gate.wait(2)
        return "계산기 켜줘"

    early = EarlyEnd(slow, Vad(), run_async=lambda fn: threading.Thread(target=fn, daemon=True).start())
    early.pause(b"abc", 1)
    threading.Timer(0.05, gate.set).start()
    assert early.text_for(b"abc") == "계산기 켜줘"


def test_the_listener_ends_a_finished_sentence_before_the_full_pause():
    streams, utterances = [], []
    vad = EnergyVAD(early_ms=240, end_ms=900)
    early = EarlyEnd(lambda a: "메모장 열어줘", vad, run_async=lambda fn: fn())
    li = LiveListener(vad, lambda: None, utterances.append, early=early,
                      stream_factory=lambda cb: streams.append(FakeStream(cb)) or streams[-1])
    li.start()
    for level, ms in [(0.001, 600), (0.2, 400), (0.001, 400)]:  # 400 ms of quiet: under end_ms
        pcm = sound(level, ms)
        for i in range(0, len(pcm), 960):
            streams[0].callback(pcm[i:i + 960], 480, None, None)
    assert len(utterances) == 1
    assert early.text_for(utterances[0]) == "메모장 열어줘"


def test_make_live_listener_follows_the_config():
    from dataclasses import replace

    from triple.config import Config, fastest
    from triple.live import make_live_listener

    on = make_live_listener(Config(), lambda a: "", lambda: None, lambda a: None, echo=lambda: False,
                            stream_factory=lambda cb: None)
    assert on.early is not None and on.vad.early_frames == 260 // 30
    off = make_live_listener(replace(Config(), live_early_ms=0), lambda a: "", lambda: None, lambda a: None,
                             echo=lambda: False, stream_factory=lambda cb: None)
    assert off.early is None
    assert fastest(Config()).live_early_ms == 220


def test_live_early_ms_is_checked():
    from triple.config import Config, validate

    with pytest.raises(ValueError):
        validate(Config(live_early_ms=520))  # not under live_end_ms - 60
    validate(Config(live_early_ms=0))


class Words:
    def __init__(self):
        self.calls = 0

    def transcribe(self, audio):
        self.calls += 1
        return "다시 받아 적음"


def test_the_voice_loop_uses_the_words_from_the_pause():
    from triple.config import Config
    from triple.guard import Guard
    from triple.voice import VoiceLoop
    from tests.test_duplex import Pill, Session, Speech

    words = Words()
    loop = VoiceLoop(Config(), Session(), None, words, Speech(), Pill(), Guard(), run_async=lambda fn: fn())
    decided = []
    loop._decide_live = lambda text, early=None: decided.append(text)
    early = EarlyEnd(lambda a: "트리플 메모장 열어줘", Vad(), run_async=lambda fn: fn())
    loop.listener = type("L", (), {"early": early})()
    early.pause(b"abc", 1)
    loop._after_live(b"abc\0")
    assert decided == ["트리플 메모장 열어줘"] and words.calls == 0
    loop._after_live(b"zzz")  # nothing from a pause: transcribed as before
    assert decided[-1] == "다시 받아 적음" and words.calls == 1


def test_the_bridge_uses_words_already_heard():
    from triple.bridge import Bridge, Heard
    from triple.config import Config

    words = Words()
    b = Bridge(Config(), lambda e: None, words, Speech2(), lambda on_start, on_utt: None)
    assert b._text(Heard(b"abc", "계산기 켜줘")) == "계산기 켜줘"
    early = EarlyEnd(lambda a: "메모장 열어줘", Vad(), run_async=lambda fn: fn())
    b.listener = type("L", (), {"early": early})()
    early.pause(b"abc", 1)
    assert b._text(b"abc") == "메모장 열어줘" and words.calls == 0


class Speech2:
    def say(self, s):
        pass

    def cut(self):
        pass

    def idle(self):
        return True
