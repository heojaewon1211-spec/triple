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


def test_tools_that_may_return_a_picture_do_not_promise_only_text():
    """run_skill said `-> str` but returns the screen too: the MCP library refused the answer on Windows."""
    import inspect

    from triple.mcp_server import create_server
    from triple.config import Config

    src = inspect.getsource(create_server)
    blocks = src.split("    @server.tool()")[1:]
    wrong = [b.split("(")[0].split()[-1] for b in blocks
             if ("with_screen(" in b or "return [" in b) and b.split("\n", 2)[1].rstrip().endswith("-> str:")]
    assert wrong == []
    assert create_server(Config()) is not None
