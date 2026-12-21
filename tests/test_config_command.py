"""0.2.0: `triple config` makes the settings file (every setting explained, nothing changed) and opens it."""
from triple.config import Config, load_config, open_config, settings_template


def test_the_template_ships_with_the_package_and_explains_settings():
    text = settings_template()
    for key in ("voice_model", "voice_hint", "live_end_ms", "[shortcuts]"):
        assert key in text


def test_a_new_file_has_every_setting_commented_so_defaults_still_apply(tmp_path):
    path = tmp_path / "triple" / "config.toml"
    opened = []
    open_config(path, opener=opened.append)
    assert path.exists() and opened == [path]
    body = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert all(line.lstrip().startswith("#") for line in body)
    assert load_config(path) == Config()


def test_an_existing_file_is_opened_untouched(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('voice_model = "base"\n', encoding="utf-8")
    open_config(path, opener=lambda p: None)
    assert path.read_text(encoding="utf-8") == 'voice_model = "base"\n'


def test_uncommenting_a_line_changes_that_setting(tmp_path):
    path = tmp_path / "config.toml"
    open_config(path, opener=lambda p: None)
    text = path.read_text(encoding="utf-8").replace('# voice_model = "small"', 'voice_model = "base"')
    path.write_text(text, encoding="utf-8")
    assert load_config(path).voice_model == "base"
