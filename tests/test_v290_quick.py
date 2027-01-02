"""2.9.0: one look at a still screen does for everything that is made of it, and Claude reads no more than it needs."""
import asyncio
from types import SimpleNamespace as NS

from PIL import Image, ImageDraw

from triple.mcp_server import _Server, _untitled
from triple.screen import Geometry, Screen, changed_region


def shot(size=(1000, 600), box=None):
    img = Image.new("RGBX", size, "white")
    if box:
        ImageDraw.Draw(img).rectangle(box, fill="black")
    return NS(size=size, raw=img.tobytes(), bgra=img.tobytes())


def screen(size=(1000, 600), scale=1.0):
    s = Screen.__new__(Screen)
    s.geometry, s.monitor = Geometry(0, 0, *size, scale), {}
    return s


def test_frames_are_compared_as_pictures_are():
    s = screen()
    assert s.what_changed(shot(), shot()) == "none"
    assert s.what_changed(shot(), shot(box=(5, 5, 8, 8))) == "none"  # a caret
    assert s.what_changed(shot(), shot(box=(100, 100, 199, 149))) == (76, 76, 224, 174)
    assert s.what_changed(shot(), shot(box=(0, 0, 900, 500))) is None
    assert s.what_changed(shot(), shot((500, 300))) is None  # another monitor


def test_a_large_screen_is_compared_as_it_is_and_told_in_the_points_of_the_picture():
    s = screen((2000, 1200), 0.5)
    assert s.what_changed(shot((2000, 1200)), shot((2000, 1200), (200, 200, 399, 299))) == (76, 76, 224, 174)
    assert s.what_changed(shot((2000, 1200)), shot((2000, 1200), (10, 10, 15, 29))) == "none"  # a caret is four times as many points here
    a, b = (Image.new("RGB", (1000, 600), c) for c in ("white", "white"))
    assert changed_region(a, b) == "none"


def test_one_frame_gives_the_signature_and_the_picture():
    s, taken = screen((2000, 1200), 0.5), []
    s._grab_raw = lambda box: taken.append(1) or shot((2000, 1200), (0, 0, 900, 900))
    frame = s.frame()
    assert s.screenshot(frame).size == (1000, 600) and s.signature(frame) == s.signature(frame) and len(taken) == 1
    assert s.signature() == s.signature(frame) and len(taken) == 2


def test_schemas_have_no_titles_but_keep_a_field_of_that_name():
    given = {"title": "aArguments", "type": "object", "properties": {"title": {"title": "Title", "type": "string"}, "n": {"anyOf": [{"title": "N", "type": "integer"}]}}, "required": ["title"]}
    assert _untitled(given) == {"type": "object", "properties": {"title": {"type": "string"}, "n": {"anyOf": [{"type": "integer"}]}}, "required": ["title"]}


def test_what_answers_in_words_says_them_once():
    """With a schema for the answer, Claude Code hands on {"result": "...\\n..."} in place of the words."""
    server = _Server("t")

    @server.tool()
    def say(name: str) -> str:
        """Says it."""
        return f'"{name}"\n둘'

    got = asyncio.run(server.call_tool("say", {"name": "가"}))
    content = getattr(got, "content", got)
    assert getattr(got, "structured_content", None) is None and [c.text for c in content] == ['"가"\n둘']
    tool, = asyncio.run(server.list_tools())
    assert "title" not in str(getattr(tool, "input_schema", None) or tool.inputSchema)


def test_what_is_begun_aside_is_waited_for_and_says_what_went_wrong():
    import pytest

    from triple.direct import aside

    assert aside(lambda: 7)() == 7
    with pytest.raises(ZeroDivisionError):
        aside(lambda: 1 / 0)()


def test_settling_hands_on_what_it_saw_last(tmp_path):
    from triple.config import Config
    from triple.direct import DirectTools

    frames = [NS(size=(8, 8), raw=bytes([n])) for n in (1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2)]
    left = list(frames)
    t = DirectTools(Config(), lambda cfg: None, mode_file=tmp_path / "mode")
    t._rt = NS(screen=NS(frame=lambda: left.pop(0) if len(left) > 1 else left[0], signature=lambda f: f.raw))
    assert t.settle().raw == b"\x02"
    t._rt = NS(screen=NS(signature=lambda: b"1"))
    assert t.settle() is None  # a screen that gives only its signature


def test_the_file_of_a_stop_is_read_again_only_when_it_was_written(tmp_path, monkeypatch):
    import os

    from triple import runtime

    path, reads = tmp_path / "mode", []
    # only of this file: what earlier tests left running (triple-stop-file) looks at its own ten times a second
    monkeypatch.setattr(runtime, "read_json", lambda p, default, _was=runtime.read_json: (str(p) == str(path) and reads.append(1)) or _was(p, default))
    assert not runtime.stop_requested_after(0, path) and not reads
    runtime.request_stop(path)
    os.utime(path, (1_700_000_000, 1_700_000_000))  # written long ago
    reads.clear()
    real, as_it_is = os.stat, os.stat(path)
    with monkeypatch.context() as m:  # a virus scanner that has the file for a moment makes Windows tell it otherwise, and then it is read once more, as it should be
        m.setattr(os, "stat", lambda p, *a, **k: as_it_is if str(p) == str(path) else real(p, *a, **k))
        assert all(runtime.stop_requested_after(0, path) for _ in range(20)) and len(reads) == 1
    runtime.write_busy(True, path)
    assert runtime.read_busy(path) and runtime.stop_requested_after(0, path)
