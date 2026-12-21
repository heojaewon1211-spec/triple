import array

import pytest

from triple.live import EnergyVAD, is_echo, wake

RATE = 16000


def sound(level, ms):
    """PCM whose RMS is `level` (0..1), alternating sign like a voice-ish square wave."""
    n = RATE * ms // 1000
    v = int(level * 32767)
    return array.array("h", [v if i % 2 else -v for i in range(n)]).tobytes()


def run(vad, *pieces):
    events = []
    for level, ms in pieces:
        pcm = sound(level, ms)
        for i in range(0, len(pcm), 960):  # 30 ms chunks, like the mic callback
            events += vad.feed(pcm[i:i + 960])
    return events


def test_silence_gives_nothing():
    assert run(EnergyVAD(), (0.0, 2000)) == []


def test_a_spoken_phrase_is_one_utterance_with_pre_roll():
    ev = run(EnergyVAD(), (0.001, 600), (0.2, 300), (0.001, 800))
    kinds = [e[0] for e in ev]
    assert kinds == ["start", "end"]
    seconds = len(ev[1][1]) / 2 / RATE
    assert 0.55 <= seconds <= 1.5  # 300 ms voice + 300 ms pre-roll + the trailing silence


def test_a_short_blip_is_ignored():
    assert run(EnergyVAD(), (0.001, 600), (0.3, 60), (0.001, 900)) == []


def test_steady_noise_is_learned_not_heard():
    ev = run(EnergyVAD(), (0.05, 3000))
    starts = [e for e in ev if e[0] == "start"]
    assert len(starts) <= 1
    vad = EnergyVAD()
    run(vad, (0.05, 4000))
    assert run(vad, (0.05, 3000)) == []  # once learned, the same noise starts nothing


def test_while_triple_speaks_only_a_clear_voice_barges_in():
    talking = EnergyVAD(echo=lambda: True)
    assert run(talking, (0.001, 600), (0.05, 400), (0.001, 900)) == []
    assert [e[0] for e in run(talking, (0.2, 400), (0.001, 900))] == ["start", "end"]


def test_very_long_speech_is_cut_at_the_cap():
    ev = run(EnergyVAD(max_s=2), (0.001, 300), (0.2, 4000))
    assert ev and ev[0][0] == "start" and any(e[0] == "end" for e in ev)
    assert len([e for e in ev if e[0] == "end"][0][1]) / 2 / RATE <= 2.5


@pytest.mark.parametrize("text,command", [
    ("트리플, 메모장 열어줘", "메모장 열어줘"),
    ("트리플아 메모장 열어줘", "메모장 열어줘"),
    ("트리플야. 계산기", "계산기"),
    ("트리풀 메모장 열어줘", "메모장 열어줘"),
    ("트리블, 검색해줘", "검색해줘"),
    ("테리플", ""),  # Whisper's hearing of a quick "트리플"
    ("테리플, 스크롤 내려", "스크롤 내려"),
    ("트리펄 메모장 열어줘", "메모장 열어줘"),
    ("테리플이 뭐야", None),
    ("트리프라 이메일 확인해줘", "이메일 확인해줘"),
    ("트리플스크롤 내려", "스크롤 내려"),  # Whisper sometimes glues the name to the next word
    ("트리플메모장 열어줘", "메모장 열어줘"),
    ("트리플이 뭐야", None),
    ("트리플을 설치해줘", None),
    ("트리플은 좋아", None),
    ("트리플도 돼?", None),
    ("트리플하고 놀자", None),
    ("트리플s", None),  # "트리플아" as it is pronounced
    ("Triple, open notepad", "open notepad"),
    ("트리플", ""),
    ("트리플!", ""),
    ("메모장 열어줘", None),
    ("트리플이 뭐야", None),
    ("오늘 트리플 크라운 봤어", None),
])
def test_wake(text, command):
    assert wake(text) == command


def test_echo():
    recent = ["메모장을 열게요.", "다 했어요."]
    assert is_echo("메모장을 열게요", recent)
    assert is_echo("메모장 을 열게 요!", recent)
    assert not is_echo("계산기 열어줘", recent)
    assert not is_echo("메모장 열어줘", [])


# Task 3: the listener ----------------------------------------------------------------------
from triple.live import LiveListener  # noqa: E402


class FakeStream:
    def __init__(self, callback):
        self.callback, self.started, self.closed = callback, False, False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        self.closed = True


def test_listener_turns_the_stream_into_utterances():
    streams, starts, utterances = [], [], []
    li = LiveListener(EnergyVAD(), lambda: starts.append(1), utterances.append,
                      stream_factory=lambda cb: streams.append(FakeStream(cb)) or streams[-1])
    li.start()
    assert li.running and streams[0].started
    for level, ms in [(0.001, 600), (0.2, 400), (0.001, 900)]:
        pcm = sound(level, ms)
        for i in range(0, len(pcm), 3200):
            streams[0].callback(pcm[i:i + 3200], 1600, None, None)
    assert starts == [1] and len(utterances) == 1
    li.stop()
    assert not li.running and streams[0].closed
    li.stop()  # twice is fine


def test_while_triple_speaks_a_short_loud_burst_does_not_barge_in():
    talking = EnergyVAD(echo=lambda: True)
    assert run(talking, (0.001, 600), (0.2, 300), (0.001, 900)) == []  # a clap, a key, an echo peak


@pytest.mark.parametrize("heard,said", [("네", "네?"), ("좋아", "좋아요."), ("응", "응?")])
def test_short_answers_are_not_mistaken_for_echo(heard, said):
    assert not is_echo(heard, [said])


def test_the_end_of_a_sentence_is_heard_quickly():
    vad = EnergyVAD()
    assert vad.end_frames * 30 <= 550
    ev = run(vad, (0.001, 600), (0.2, 300), (0.001, 600))
    assert [e[0] for e in ev] == ["start", "end"]
