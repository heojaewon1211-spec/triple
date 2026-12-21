"""0.2.0: Whisper is told Triple's words, so "트리플" and app names are written down right more often."""
from triple.config import Config
from triple.hearing import Transcriber, make_transcriber, voice_prompt


class Model:
    def __init__(self):
        self.kwargs = None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        return [], None


def test_the_prompt_names_triple_and_the_sites():
    prompt = voice_prompt(Config())
    assert prompt.startswith("트리플, ")
    for word in ("메모장", "유튜브", "이메일", "깃허브"):
        assert word in prompt


def test_your_own_shortcuts_join_the_prompt():
    cfg = Config(shortcuts={"사내위키": "https://wiki.example.com"})
    assert "사내위키" in voice_prompt(cfg)


def test_the_hint_can_be_turned_off_and_is_korean_only():
    assert voice_prompt(Config(voice_hint=False)) is None
    assert voice_prompt(Config(voice_language="en")) is None


def test_the_prompt_reaches_whisper():
    model = Model()
    t = Transcriber(factory=lambda name: model, to_audio=lambda a: a, prompt="트리플, 메모장.")
    t.transcribe(b"\0\0")
    assert model.kwargs["initial_prompt"] == "트리플, 메모장."


def test_no_prompt_sends_none():
    model = Model()
    Transcriber(factory=lambda name: model, to_audio=lambda a: a).transcribe(b"\0\0")
    assert model.kwargs.get("initial_prompt") is None


def test_make_transcriber_follows_the_config():
    t = make_transcriber(Config(voice_model="base"))
    assert t.model_name == "base" and t.prompt and "트리플" in t.prompt


# first run: the model download is said, not silent ------------------------------------------------
from triple.hearing import load_with_notice  # noqa: E402


class Loads:
    def __init__(self):
        self.loaded = False

    def load(self):
        self.loaded = True


def test_a_first_download_is_announced_then_done():
    said = []
    t = Loads()
    load_with_notice(t, said.append, cached=lambda: False)
    assert t.loaded and len(said) == 2
    assert "처음" in said[0] and "MB" in said[0] and "준비" in said[1]


def test_a_cached_model_loads_quietly():
    said = []
    load_with_notice(Loads(), said.append, cached=lambda: True)
    assert said == []


def test_a_failed_download_says_why():
    said = []

    class Fails:
        def load(self):
            raise OSError("no network")

    import pytest
    with pytest.raises(OSError):
        load_with_notice(Fails(), said.append, cached=lambda: False)
    assert "no network" in said[-1]
