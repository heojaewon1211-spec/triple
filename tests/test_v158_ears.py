"""1.5.8: faster ears open what they heard as an exactly known name; Whisper decides at the end."""
import struct
import time

import pytest

from triple.config import Config
from triple.fastears import FastEars, _hotwords, bpe_vocab, make_fast_ears
from triple.live import EnergyVAD, LiveListener

from test_fast_paths import E, desk, reflex  # noqa: F401 - fixtures
from test_v156 import Talk


@pytest.fixture
def talk(tmp_path, reflex):  # noqa: F811
    t = Talk(tmp_path, reflex(E("로그인", rect=(0, 0, 90, 30)))[0])
    t.b.on_start()
    return t


def test_it_opens_at_once_and_whisper_agrees(talk):
    talk.b.on_quick_text("크롬")
    assert talk.did == []
    talk.b.on_quick_text("크롬 들어가서")
    assert talk.did == ["앱 크롬"]
    talk.b.on_partial_text("크롬")  # Whisper is not that far yet
    talk.b.on_partial_text("크롬 들어가서 이메일에 들어간 후")  # and here it is ahead
    talk.b.on_quick_text("크롬 들어가서 이 매일에 들어간 후 안 익은")
    assert talk.did == ["앱 크롬", "사이트 이메일"]
    talk.b._decide("크롬 들어가서 이메일에 들어간 후 안 읽은 메일 정리해줘", called_already=False)
    assert talk.did == ["앱 크롬", "사이트 이메일"] and "only what is left: 안 읽은 메일 정리해줘" in talk.to_claude[0]


@pytest.mark.parametrize("heard", ["그럼 들어가서", "유튜버 켜줘", "크롬 열어", "크롬 열지 말고", "크롬 들어가서 아니", "로그인 눌러줘",
                                   "스크롤 내려줘", "멈춰"])
def test_what_it_never_does(talk, heard):
    talk.b.on_quick_text(heard)
    assert talk.did == []


def test_heard_wrongly_whispers_words_are_done(talk):
    talk.b.on_quick_text("계산기 켜고")
    assert talk.did == ["앱 계산기"]
    talk.b._decide("크롬 들어가서 날씨 정리해줘", called_already=False)
    assert "크롬 들어가서 날씨 정리해줘" in talk.to_claude[0] and "done too early" in talk.to_claude[0] and "계산기 열기" in talk.to_claude[0]  # closed again where Triple can


def test_it_does_not_disturb_a_button_whisper_heard(talk):
    """The press waits a moment for "말고"; other words from the faster ears meanwhile do not stop it."""
    talk.b.ahead._sleep = lambda s: talk.b.on_quick_text("노그인 눌러 줘")
    talk.b.on_partial_text("로그인 누르고 기다려")
    talk.b.on_partial_text("로그인 누르고 기다려줘")
    assert talk.did == ["누름 로그인"]


def test_outside_a_talk_only_after_the_name(talk):
    talk.b.talking = False
    talk.b.on_quick_text("크롬 들어가서")
    assert talk.did == []
    talk.b.on_quick_text("트리플 크롬 들어가서")
    assert talk.did == ["앱 크롬"]


def test_the_sound_goes_in_once_and_in_order():
    got = []

    class Fast:
        def begin(self): got.append("begin")
        def feed(self, pcm): got.append(pcm) if pcm else None
        def end(self): got.append("end")

    ended = []
    li = LiveListener(EnergyVAD(), lambda: None, ended.append, stream_factory=lambda c: None)
    li.fast = Fast()
    quiet, loud = b"\x01\x00" * 480, struct.pack("<h", 9000) * 480
    for block in [quiet] * 20 + [loud] * 30 + [quiet] * 30:
        li._callback(block, 480, None, None)
    assert got[0] == "begin" and got[-1] == "end" and len(ended) == 1
    sound = b"".join(got[1:-1])
    assert ended[0].startswith(sound) and len(ended[0]) - len(sound) <= 960


class Recognizer:
    def create_stream(self):
        return type("S", (), {"n": 0, "accept_waveform": lambda s, rate, x: setattr(s, "n", s.n + 1)})()

    def is_ready(self, s): return False
    def decode_stream(self, s): ...
    def get_result(self, s): return f"말 {s.n}"


def until(check):
    end = time.time() + 5
    while not check() and time.time() < end:
        time.sleep(0.01)
    assert check()


def test_each_sentence_starts_anew():
    got = []
    ears = FastEars(got.append)
    ears.feed(b"\0\0")  # no model yet: nothing piles up
    assert ears._queue.empty()
    ears.use(Recognizer())
    for _ in range(2):
        ears.begin()
        ears.feed(b"\0\0")
        n = len(got)
        until(lambda: len(got) > n)
        ears.end()
    assert got == ["말 1", "말 1"]


def test_without_the_model_everything_is_as_before():
    said = []

    def none(*a):
        raise OSError("offline")

    ears = make_fast_ears(Config(), lambda t: None, said.append, recognizer=none, files=none)
    ears.loader.join(5)
    assert ears._recognizer is None and "전처럼 들어요" in said[-1]
    for off in (Config(fast_ears=False), Config(early_actions=False), Config(voice_language="en")):
        assert make_fast_ears(off, lambda t: None, recognizer=none, files=none) is None


def test_names_and_vocabulary():
    words = _hotwords(["크롬", "Google Chrome", "크롬", "네이버 웨일"]).splitlines()
    assert words.count("크롬") == 1 and "네이버 웨일 켜줘" in words and not any("Chrome" in w for w in words)
    piece = b"\x0a\x03" + "가".encode() + b"\x15" + struct.pack("<f", -1.5)
    assert bpe_vocab(b"\x0a" + bytes([len(piece)]) + piece + b"\x10\x05") == "가\t-1.5\n"


# the names on the screen ------------------------------------------------------------------------------------
def test_whisper_is_told_the_names_on_the_screen(tmp_path, reflex):  # noqa: F811
    from triple.hearing import Transcriber

    given = []

    class Model:
        def transcribe(self, audio, **kw):
            given.append(kw["initial_prompt"])
            return [type("S", (), {"text": "역사 보기 물러져", "no_speech_prob": 0, "avg_logprob": 0, "compression_ratio": 1})()], None

    r = reflex(E("역사 보기", "Hyperlink"), E("비밀", "Edit"), E("숨은 것", hidden=True), E("Settings"), E("가" * 13), E("메모장"))[0]
    t = Talk(tmp_path, r)
    ears = t.b.transcriber = Transcriber(factory=lambda n: Model(), to_audio=lambda a: a, prompt="트리플, 메모장 열어줘.")
    t.b.on_start()
    assert ears.transcribe(b"\0" * 32000) == "역사 보기 눌러줘" and given == ["트리플, 메모장 열어줘, 역사 보기."]
    r.direct.uia.elements = []
    t.b.on_start()  # another screen: the names of the last one are gone
    ears.transcribe(b"\0" * 32000)
    assert given[1] == "트리플, 메모장 열어줘."
