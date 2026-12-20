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
