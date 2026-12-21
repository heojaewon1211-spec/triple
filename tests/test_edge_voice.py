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
    assert isinstance(make_speaker(1, Config(voice_engine="edge")), EdgeSpeaker)
    assert not isinstance(make_speaker(1, Config()), EdgeSpeaker)  # off unless chosen: text leaves the PC


def test_an_unknown_engine_is_refused():
    import pytest

    from triple.config import validate

    with pytest.raises(ValueError):
        validate(Config(voice_engine="robot"))
