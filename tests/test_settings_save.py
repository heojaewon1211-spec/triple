"""0.3.0: the settings window changes values in config.toml and keeps the user's comments and layout."""
import pytest

from triple.config import load_config, save_settings


def test_values_are_changed_in_place_and_comments_kept(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('# my notes\nlive = false               # dry run unless true\n# voice_engine = "windows"   # or edge\n'
                 '\n[shortcuts]\n"메일" = "https://mail.google.com"\n', encoding="utf-8")
    save_settings({"live": True, "voice_engine": "edge", "screen_watch_fps": 0.0, "voice_name": 'a "b"'}, p)
    text = p.read_text(encoding="utf-8")
    assert "# my notes" in text and "live = true               # dry run unless true" in text
    assert 'voice_engine = "edge"   # or edge' in text
    assert text.index("screen_watch_fps") < text.index("[shortcuts]")  # new keys above any table
    cfg = load_config(p)
    assert cfg.live and cfg.voice_engine == "edge" and cfg.screen_watch_fps == 0.0 and cfg.voice_name == 'a "b"'
    assert cfg.shortcuts["메일"] == "https://mail.google.com"


def test_a_new_file_gets_the_explained_template(tmp_path):
    p = tmp_path / "config.toml"
    save_settings({"live": True}, p)
    text = p.read_text(encoding="utf-8")
    assert "live = true" in text and "# voice_model" in text  # the rest still explained and off
    assert load_config(p).live


def test_a_bad_value_changes_nothing(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("live = false\n", encoding="utf-8")
    with pytest.raises(ValueError):
        save_settings({"voice_engine": "robot"}, p)
    assert p.read_text(encoding="utf-8") == "live = false\n"
    with pytest.raises(ValueError):
        save_settings({"no_such_setting": 1}, p)


def test_a_file_saved_with_a_bom_is_read_and_changed(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes(b"\xef\xbb\xbflive = true\n")
    assert load_config(p).live
    save_settings({"live": False}, p)
    assert not load_config(p).live


def test_a_mistake_names_the_file_and_line(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("live = maybe\n", encoding="utf-8")
    with pytest.raises(ValueError, match="config.toml.*line 1"):
        load_config(p)


def test_without_a_console_an_error_is_shown(tmp_path, monkeypatch):
    import sys

    from triple import cli

    shown = []
    monkeypatch.setattr(cli, "_error_box", shown.append)
    monkeypatch.setattr(cli, "cmd_schedule", lambda args: 1 / 0)
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(ZeroDivisionError):
        cli.main(["schedule"])
    assert "ZeroDivisionError" in shown[0]
