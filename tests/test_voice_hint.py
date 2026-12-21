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
