"""Faster replies: lean prompts, low effort, quick speech-to-text, a Fastest mode."""
from types import SimpleNamespace as NS

import pytest

from triple.claude_session import claude_command
from triple.config import Config, fastest
from triple.hearing import Transcriber


def test_prompt_replaces_claude_codes_long_default():
    cmd = claude_command("m", None, "p.txt", claude="claude")
    assert cmd[cmd.index("--system-prompt-file") + 1] == "p.txt"
    assert "--append-system-prompt-file" not in cmd and "--bare" not in cmd


def test_effort_is_passed_when_set():
    cmd = claude_command(None, None, "p", claude="claude", effort="low")
    assert cmd[cmd.index("--effort") + 1] == "low"
    assert "--effort" not in claude_command(None, None, "p", claude="claude")


def test_talker_thinks_little_by_default():
    cfg = Config()
    assert cfg.voice_effort == "low" and cfg.duplex_worker_effort == "medium"


def test_fastest_mode():
    cfg = fastest(Config())
    assert (cfg.duplex_worker_model, cfg.duplex_worker_effort) == ("haiku", "low")
    assert cfg.mouse_speed == "instant" and cfg.voice_rate >= 2 and cfg.type_delay_ms <= 3


def test_bad_effort_rejected(tmp_path):
    from triple.config import load_config

    p = tmp_path / "c.toml"
    p.write_text('voice_effort = "turbo"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="effort"):
        load_config(p)


class Model:
    def __init__(self):
        self.kw = None

    def transcribe(self, audio, **kw):
        self.kw = kw
        return iter([NS(text="안녕")]), None


def test_transcription_skips_work_already_done():
    m = Model()
    t = Transcriber(factory=lambda name: m, to_audio=lambda b: b)
    assert t.transcribe(b"x") == "안녕"
    assert m.kw["vad_filter"] is True and m.kw["without_timestamps"] is True
    assert m.kw["condition_on_previous_text"] is False and m.kw["beam_size"] == 1


def test_whisper_uses_the_gpu_when_there_is_one():
    from triple.hearing import whisper_device

    assert whisper_device(cuda_devices=1) == ("cuda", "float16")
    assert whisper_device(cuda_devices=0) == ("cpu", "int8")


def test_fastest_also_hears_the_end_sooner():
    assert fastest(Config()).live_end_ms <= 420 < Config().live_end_ms


def test_fastest_reaches_every_command(tmp_path):
    import triple.cli as cli

    seen = {}
    old = cli.cmd_mcp
    cli.cmd_mcp = lambda a: seen.setdefault("cfg", cli._cfg_from_args(a)) and 0
    try:
        cli.main(["mcp", "--fastest", "--config", str(tmp_path / "none.toml")])
    finally:
        cli.cmd_mcp = old
    assert seen["cfg"].mouse_speed == "instant"


# the result of an action comes back with it ------------------------------------------------
def _server(live, **cfg):
    import asyncio

    from PIL import Image as PILImage

    from triple.direct import Runtime
    from triple.guard import Guard
    from triple.mcp_server import create_server
    from test_core import RecordingOverlay

    class Scr:
        from triple.screen import Geometry

        geometry = Geometry(0, 0, 100, 100, 1.0)

        def screenshot(self):
            return PILImage.new("RGB", (100, 100), "white")

    class Exec:
        def run(self, name, params):
            return "OK"

    server = create_server(Config(live=live, action_settle_ms=0, **cfg), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(Scr(), Exec(), RecordingOverlay(), Guard()))

    def call(tool, args):
        res = asyncio.run(server.call_tool(tool, args))
        blocks = res.content if hasattr(res, "content") else (res[0] if isinstance(res, tuple) else res)
        return [getattr(b, "type", None) for b in blocks]

    return call


def test_live_actions_return_the_screen_after():
    call = _server(live=True, action_changed_only=False)
    assert call("click", {"x": 1, "y": 1}) == ["text", "image"]
    assert call("press_key", {"keys": "Return"}) == ["text", "image"]
    assert call("type_text", {"text": "안녕"}) == ["text"]  # typing rarely changes the screen


def test_a_screen_that_did_not_change_sends_no_picture():
    """0.2.2 (action_changed_only, the default): the fake screen never changes, so only words go back."""
    call = _server(live=True)
    assert call("click", {"x": 1, "y": 1}) == ["text"]


def test_dry_run_actions_do_not():
    assert _server(live=False)("click", {"x": 1, "y": 1}) == ["text"]


def test_it_can_be_turned_off():
    assert _server(live=True, action_screenshots=False)("click", {"x": 1, "y": 1}) == ["text"]


def test_blocked_actions_return_no_picture():
    assert _server(live=True)("press_key", {"keys": "super+l"}) == ["text"]


# live listening is the default ---------------------------------------------------------------
def test_voice_listens_all_the_time_by_default():
    assert Config().voice_always is True


def test_push_to_talk_only_is_a_choice(tmp_path):
    import triple.cli as cli

    seen = {}
    old = cli.cmd_voice
    cli.cmd_voice = lambda a: seen.setdefault("cfg", cli._voice_cfg(a)) and 0
    try:
        cli.main(["voice", "--push-to-talk", "--config", str(tmp_path / "none.toml")])
        assert seen.pop("cfg").voice_always is False
        cli.main(["voice", "--config", str(tmp_path / "none.toml")])
        assert seen.pop("cfg").voice_always is True
    finally:
        cli.cmd_voice = old



# speed review fixes ------------------------------------------------------------------------
class Seg(NS):
    pass


def test_cuda_that_fails_at_transcribe_time_falls_back_to_the_cpu():
    class Broken:
        def transcribe(self, audio, **kw):
            raise RuntimeError("Library cublas64_12.dll is not found")

    cpu = Model()
    t = Transcriber(factory=lambda name: Broken(), to_audio=lambda b: b, cpu_factory=lambda name: cpu)
    assert t.transcribe(b"x") == "안녕"
    assert t.transcribe(b"y") == "안녕" and cpu.kw is not None


def test_whisper_hallucinations_on_noise_are_dropped():
    class Noisy:
        def __init__(self, segs):
            self.segs = segs

        def transcribe(self, audio, **kw):
            return iter(self.segs), None

    def run(*segs):
        return Transcriber(factory=lambda n: Noisy(list(segs)), to_audio=lambda b: b).transcribe(b"x")

    assert run(Seg(text="시청해 주셔서 감사합니다.", no_speech_prob=0.1, avg_logprob=-0.3)) == ""
    assert run(Seg(text="구독과 좋아요 부탁드립니다", no_speech_prob=0.1, avg_logprob=-0.3)) == ""
    assert run(Seg(text="메모장", no_speech_prob=0.9, avg_logprob=-1.5)) == ""
    assert run(Seg(text="메모장 열어줘", no_speech_prob=0.2, avg_logprob=-0.4)) == "메모장 열어줘"


@pytest.mark.parametrize("live,word", [(True, "LIVE"), (False, "DRY RUN")])
def test_worker_prompt_carries_the_mode_and_tool_basics(live, word):
    from triple.duplex import worker_prompt

    text = worker_prompt(live)
    assert word in text and "top-left" in text and "zoom" in text and "open_shortcut" in text
