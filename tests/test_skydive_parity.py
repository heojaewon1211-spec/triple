"""Skydive-style behaviour on Claude: fast model, screen with every request, JPEG, visible mouse, drawing, typing."""
import io
import json
from types import SimpleNamespace as NS

import pytest
from PIL import Image as PILImage

from triple.actions import Executor
from triple.claude_session import ClaudeSession, claude_command
from triple.config import Config, load_config
from triple.screen import Geometry


def test_voice_uses_a_fast_model_by_default():
    assert Config().voice_claude_model == "haiku"
    cmd = claude_command("m", None, "p", claude="claude", model="haiku")
    assert cmd[cmd.index("--model") + 1] == "haiku"
    assert "--model" not in claude_command("m", None, "p", claude="claude")


def test_screen_goes_with_the_request():
    class P:
        def __init__(self, args):
            self.args, self.written = args, []
            self.stdin = NS(write=self.written.append, flush=lambda: None)
            self.stdout = iter(['{"type":"result","subtype":"success","is_error":false,"result":""}\n'])
            self.stderr = iter([])

        def poll(self):
            return None

    procs = []
    s = ClaudeSession(lambda r: ["claude"], env={}, popen=lambda a, **k: procs.append(P(a)) or procs[-1])
    list(s.send("메모장 열어줘", images=[b"\xff\xd8jpegdata"]))
    msg = json.loads(procs[0].written[0])["message"]
    image, text = msg["content"]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert text == {"type": "text", "text": "메모장 열어줘"}


def test_screenshots_are_jpeg_by_default():
    from triple.mcp_server import encode_image

    assert Config().screenshot_format == "jpeg"
    img = PILImage.new("RGB", (64, 32), "white")
    out = encode_image(img, "jpeg", 80)
    assert out.data[:2] == b"\xff\xd8" and "jpeg" in str(out._mime_type if hasattr(out, "_mime_type") else out.format)
    assert encode_image(img, "png", 80).data[:4] == b"\x89PNG"


def test_bad_screenshot_format_rejected(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('screenshot_format = "gif"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="screenshot_format"):
        load_config(p)


class Mouse:
    def __init__(self):
        self._pos, self.path = (0, 0), []

    @property
    def position(self):
        return self._pos

    @position.setter
    def position(self, p):
        self._pos = p
        self.path.append(p)


def test_mouse_glides_when_a_speed_is_set():
    m = Mouse()
    ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=m, keyboard=object(), move_seconds=0.05)
    ex._move([500, 400])
    assert m.path[-1] == (500, 400) and len(m.path) > 3
    xs = [p[0] for p in m.path]
    assert xs == sorted(xs)


def test_mouse_jumps_when_instant():
    m = Mouse()
    ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=m, keyboard=object(), move_seconds=0)
    ex._move([500, 400])
    assert m.path == [(500, 400)]


def test_mouse_speed_setting(tmp_path):
    from triple.actions import MOUSE_SPEEDS

    assert Config().mouse_speed == "fast" and MOUSE_SPEEDS["instant"] == 0
    assert MOUSE_SPEEDS["slow"] > MOUSE_SPEEDS["normal"] > MOUSE_SPEEDS["fast"] > 0
    p = tmp_path / "c.toml"
    p.write_text('mouse_speed = "warp"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="mouse_speed"):
        load_config(p)


def test_voice_rate_setting(tmp_path):
    assert Config().voice_rate == 1
    p = tmp_path / "c.toml"
    p.write_text("voice_rate = 12\n", encoding="utf-8")
    with pytest.raises(ValueError, match="voice_rate"):
        load_config(p)


# drawing on the screen ---------------------------------------------------------------------
def _tools():
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard
    from triple.overlay import BaseOverlay

    class Ov(BaseOverlay):
        def __init__(self):
            self.boxes, self.arrows = [], []

        def box(self, x0, y0, x1, y1, text="", seconds=6.0):
            self.boxes.append((x0, y0, x1, y1, text))

        def arrow(self, x0, y0, x1, y1, text="", seconds=6.0):
            self.arrows.append((x0, y0, x1, y1, text))

    class Scr:
        geometry = Geometry(100, 50, 2000, 1000, 0.5)  # screenshot pixels are half the screen's

    ov = Ov()
    return DirectTools(Config(), lambda c: Runtime(Scr(), None, ov, Guard())), ov


def test_highlight_draws_a_box_in_screen_coordinates():
    t, ov = _tools()
    assert t.highlight(10, 20, 110, 70, "여기") == "shown"
    assert ov.boxes == [(120, 90, 320, 190, "여기")]


def test_arrow_points_from_one_place_to_another():
    t, ov = _tools()
    assert t.arrow(0, 0, 50, 50, "이 버튼") == "shown"
    assert ov.arrows == [(100, 50, 200, 150, "이 버튼")]


def test_drawing_tools_are_listed():
    import asyncio

    from triple.direct import Runtime
    from triple.guard import Guard
    from triple.mcp_server import create_server
    from triple.overlay import BaseOverlay

    server = create_server(Config(), runtime_factory=lambda c: None,
                           direct_factory=lambda c: Runtime(None, None, BaseOverlay(), Guard()))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"highlight", "arrow"} <= names


# review fixes -----------------------------------------------------------------------------
from pathlib import Path  # noqa: E402

from triple.actions import ActionError  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["Triple.cmd", "Triple-Live.cmd", "Triple-Fastest.cmd"])
def test_launcher_block_has_no_bare_parentheses(name):
    lines = (ROOT / name).read_text(encoding="ascii").splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("if not exist"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == ")")
    for line in lines[start + 1:end]:
        stripped = line.replace("^(", "").replace("^)", "")
        assert "(" not in stripped and ")" not in stripped, line


def test_the_glide_gives_way_when_the_user_takes_the_mouse():
    m = Mouse()
    calls = {"n": 0}

    def user_active():
        calls["n"] += 1
        return calls["n"] > 3

    ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=m, keyboard=object(), move_seconds=0.2,
                  should_yield=user_active)
    with pytest.raises(ActionError, match="took"):
        ex._move([900, 900])
    assert m.path[-1] != (900, 900) and len(m.path) <= 4


def test_a_drag_glides_once_then_moves_straight():
    import time as _t

    class DragMouse(Mouse):
        def press(self, b):
            pass

        def release(self, b):
            self.released = _t.monotonic(), len(self.path)

    m = DragMouse()
    ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=m, keyboard=object(), move_seconds=0.2)
    start = _t.monotonic()
    ex.run("left_click_drag", {"start_coordinate": [100, 100], "coordinate": [500, 500]})
    assert _t.monotonic() - start < 0.2 + 12 * 0.03 + 0.12 + 0.3
    assert m.path[-1] == (500, 500)


def test_a_drag_rests_at_the_end_before_letting_go():
    """Excalidraw drew a frame 90 pixels short when the button went up right after the last move."""
    import time as _t

    class DragMouse(Mouse):
        def __setattr__(self, k, v):
            if k == "position":
                self.__dict__["moved"] = _t.monotonic()
            super().__setattr__(k, v)

        def press(self, b):
            pass

        def release(self, b):
            self.released = _t.monotonic()

    m = DragMouse()
    ex = Executor(Geometry(0, 0, 1000, 1000, 1.0), mouse=m, keyboard=object(), move_seconds=0)
    ex.run("left_click_drag", {"start_coordinate": [100, 100], "coordinate": [500, 500]})
    assert m.path[-1] == (500, 500) and m.released - m.moved >= 0.12


def test_hotkeys_avoid_common_app_shortcuts():
    cfg = Config()
    assert cfg.type_hotkey == "<ctrl>+<alt>+t" and cfg.live_hotkey == "<ctrl>+<alt>+l"


def test_screen_capture_can_be_closed():
    from triple.screen import Screen

    closed = []
    s = Screen.__new__(Screen)
    s._mss = type("M", (), {"close": lambda self: closed.append(1)})()
    s.close()
    s.close()
    assert closed == [1]
