from triple.config import Config, load_config


def test_voice_config_defaults():
    cfg = Config()
    assert (cfg.voice_model, cfg.voice_language, cfg.voice_speak_replies) == ("small", "ko", True)


def test_voice_config_from_toml(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('voice_model = "medium"\nvoice_language = "en"\nvoice_speak_replies = false\n', encoding="utf-8")
    cfg = load_config(p)
    assert (cfg.voice_model, cfg.voice_language, cfg.voice_speak_replies) == ("medium", "en", False)
