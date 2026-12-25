"""0.2.1: an opt-in natural voice (Microsoft Edge's neural voices), falling back to Windows' own voice."""
from pathlib import Path

from triple.config import Config
from triple.speech import EdgeSpeaker, decode_mp3, edge_rate, make_speaker


class Fallback:
    def __init__(self):
        self.said = []

    def say(self, text, should_stop):
        self.said.append(text)
        return "spoken"


def test_a_real_mp3_decodes_to_pcm():
    pcm, rate = decode_mp3((Path(__file__).parent / "data_hello.mp3").read_bytes())
    assert rate == 24000 and len(pcm) > 24000 * 2  # more than a second of 16-bit samples


def test_it_speaks_with_the_neural_voice():
    played, asked = [], []

    def synth(text, voice, rate):
        asked.append((text, voice, rate))
        return b"mp3"

    fb = Fallback()
    sp = EdgeSpeaker(fallback=fb, synth=synth, decode=lambda b: (b"\0\0" * 100, 24000),
                     play=lambda pcm, rate, stop: played.append((len(pcm), rate)) or "spoken")
    assert sp.say("안녕하세요", lambda: False) == "spoken"
    assert asked == [("안녕하세요", "ko-KR-SunHiNeural", "+8%")] and played == [(200, 24000)] and fb.said == []


def test_offline_falls_back_to_the_windows_voice():
    def synth(text, voice, rate):
        raise OSError("no network")

    fb = Fallback()
    sp = EdgeSpeaker(fallback=fb, synth=synth, decode=lambda b: (b"", 24000), play=lambda *a: "spoken")
    assert sp.say("안녕하세요", lambda: False) == "spoken" and fb.said == ["안녕하세요"]


def test_a_stop_while_speaking_stops():
    sp = EdgeSpeaker(fallback=Fallback(), synth=lambda *a: b"x", decode=lambda b: (b"\0\0" * 10, 24000),
                     play=lambda pcm, rate, stop: "stopped" if stop() else "spoken")
    assert sp.say("길게 말하기", lambda: True) == "stopped"


def test_a_stop_before_speaking_says_nothing():
    calls = []
    sp = EdgeSpeaker(fallback=Fallback(), synth=lambda *a: calls.append(1) or b"x",
                     decode=lambda b: (b"\0\0", 24000), play=lambda *a: "spoken")
    assert sp.say("안녕", lambda: True) == "stopped"


def test_rates_follow_the_windows_scale():
    assert edge_rate(0) == "+0%" and edge_rate(1) == "+8%" and edge_rate(3) == "+24%" and edge_rate(-2) == "-16%"


def test_the_engine_is_chosen_in_the_settings(monkeypatch):
    import triple.speech as speech

    monkeypatch.setattr(speech.sys, "platform", "win32")
    monkeypatch.setattr(speech, "missing_for_edge", lambda: [])
    assert isinstance(make_speaker(1, Config(voice_engine="edge")), EdgeSpeaker)
    assert not isinstance(make_speaker(1, Config()), EdgeSpeaker)  # off unless chosen: text leaves the PC


def test_an_unknown_engine_is_refused():
    import pytest

    from triple.config import validate

    with pytest.raises(ValueError):
        validate(Config(voice_engine="robot"))


# found in the 0.2.1 review ---------------------------------------------------------------------
class FakeCommunicate:
    def __init__(self, text, voice, **kw):
        self.text = text

    async def stream(self):
        yield {"type": "audio", "data": b"mp3:" + self.text.encode()}


def test_synthesis_works_inside_a_running_event_loop(monkeypatch):
    """The MCP server calls speak from its event loop: asyncio.run there used to fail every time."""
    import asyncio
    import sys
    import types

    from triple.speech import _edge_synth

    monkeypatch.setitem(sys.modules, "edge_tts", types.SimpleNamespace(Communicate=FakeCommunicate))

    async def inside():
        return _edge_synth("안녕", "ko-KR-SunHiNeural", "+0%")

    assert asyncio.run(inside()) == "mp3:안녕".encode()


def test_queued_sentences_are_fetched_ahead_so_there_is_no_gap():
    import threading

    from triple.speech import SpeechQueue

    synth_calls, order = [], []
    first_playing, release = threading.Event(), threading.Event()

    def synth(text, voice, rate):
        synth_calls.append(text)
        return text.encode()

    def play(pcm, rate, stop):
        order.append(pcm.decode())
        if pcm == "첫 문장".encode():
            first_playing.set()
            release.wait(2)
        return "spoken"

    sp = EdgeSpeaker(fallback=Fallback(), synth=synth, decode=lambda b: (b, 24000), play=play)
    q = SpeechQueue(sp)
    q.say("첫 문장")
    q.say("둘째 문장")
    assert first_playing.wait(2)
    for _ in range(100):  # while the first plays, the second is already being fetched
        if "둘째 문장" in synth_calls:
            break
        threading.Event().wait(0.01)
    assert "둘째 문장" in synth_calls
    release.set()
    for _ in range(200):
        if q.idle():
            break
        threading.Event().wait(0.01)
    assert order == ["첫 문장", "둘째 문장"] and synth_calls.count("둘째 문장") == 1


def test_short_repeated_phrases_are_remembered():
    calls = []
    sp = EdgeSpeaker(fallback=Fallback(), synth=lambda t, v, r: calls.append(t) or b"x",
                     decode=lambda b: (b"\0\0", 24000), play=lambda *a: "spoken")
    for _ in range(3):
        sp.say("네.", lambda: False)
    assert calls == ["네."]
