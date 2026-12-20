import pytest

from triple.config import load_config


# Task 1: config ------------------------------------------------------------------------
def test_shortcuts_load(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[shortcuts]\n"깃허브" = "https://github.com"\n', encoding="utf-8")
    assert load_config(p).shortcuts == {"깃허브": "https://github.com"}


def test_shortcuts_default_empty(tmp_path):
    assert load_config(tmp_path / "missing.toml").shortcuts == {}


@pytest.mark.parametrize("url", ["file:///C:/Windows", "javascript:alert(1)", "https://", "github.com"])
def test_bad_shortcut_urls_rejected(tmp_path, url):
    p = tmp_path / "c.toml"
    p.write_text(f'[shortcuts]\nx = "{url}"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="shortcut"):
        load_config(p)


def test_speak_flag(tmp_path, monkeypatch):
    import triple.cli as cli

    seen = {}
    monkeypatch.setattr(cli, "cmd_mcp", lambda args: seen.setdefault("cfg", cli._cfg_from_args(args)) and 0)
    cli.main(["mcp", "--speak", "--config", str(tmp_path / "none.toml")])
    assert seen["cfg"].speak is True


def test_speak_off_by_default(tmp_path, monkeypatch):
    import triple.cli as cli

    seen = {}
    monkeypatch.setattr(cli, "cmd_mcp", lambda args: seen.setdefault("cfg", cli._cfg_from_args(args)) and 0)
    cli.main(["mcp", "--config", str(tmp_path / "none.toml")])
    assert seen["cfg"].speak is False
