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
    assert m.kw["vad_filter"] is False and m.kw["without_timestamps"] is True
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
