"""0.2.4: notes about changes reach Claude without hiding a blocked action's answer."""
from tests.test_speed import _server


def test_a_blocked_action_with_a_note_still_gets_no_picture(monkeypatch):
    from triple import direct as d

    monkeypatch.setattr(d.DirectTools, "take_note", lambda self: "(While you were not looking ...)")
    call = _server(live=True, action_changed_only=False)
    assert call("press_key", {"keys": "super+l"}) == ["text"]  # Blocked: words only, as before


def test_the_new_tools_are_listed():
    import asyncio

    from triple.config import Config
    from triple.mcp_server import create_server

    server = create_server(Config())
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"recent_changes", "wait_until"} <= names
