"""0.2.0: a missing API key is not a failure in `triple doctor`; voice and the Claude app need Claude Code."""
from triple import cli


def test_no_api_key_is_a_note_and_claude_code_is_checked(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: None)  # neither `ant` nor `claude`
    cli.main(["doctor"])
    out = capsys.readouterr().out
    assert "FAIL Claude credentials" not in out
    assert "--   Claude API key" in out and "triple run" in out
    assert "FAIL Claude Code" in out and "claude" in out
