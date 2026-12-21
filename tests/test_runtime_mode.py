"""The mode can change while Triple runs (from the Claude app's Triple pane): dry run, drive, guide."""
import json

import pytest

from triple.config import Config
from triple.direct import DirectTools, Runtime
from triple.guard import Guard
from triple.runtime import MODES, read_mode, write_mode
from test_core import FakeScreen, RecordingOverlay


class Exec:
    def __init__(self):
        self.calls = []

    def run(self, name, params):
        self.calls.append(name)
        return "OK"


def tools(tmp_path, live=False):
    ex = Exec()
    t = DirectTools(Config(live=live, confirm_seconds=0), lambda c: Runtime(FakeScreen(), ex, RecordingOverlay(), Guard()),
                    mode_file=tmp_path / "runtime.json")
    return t, ex


def test_modes():
    assert MODES == ("dry", "drive", "guide", "background")


def test_write_and_read(tmp_path):
    p = tmp_path / "runtime.json"
    assert read_mode(p) is None
    write_mode("drive", p)
    assert read_mode(p) == "drive"
    with pytest.raises(ValueError):
        write_mode("warp", p)


def test_a_broken_file_is_ignored(tmp_path):
    p = tmp_path / "runtime.json"
    p.write_text("{oops", encoding="utf-8")
    assert read_mode(p) is None


def test_without_a_file_the_server_flag_decides(tmp_path):
    t, ex = tools(tmp_path, live=False)
    assert "Dry run" in t.click(1, 1) and ex.calls == []


def test_the_pane_switches_to_drive(tmp_path):
    t, ex = tools(tmp_path, live=False)
    write_mode("drive", tmp_path / "runtime.json")
    assert t.click(1, 1) == "OK" and ex.calls == ["left_click"]


def test_the_pane_switches_back_to_dry_run(tmp_path):
    t, ex = tools(tmp_path, live=True)
    write_mode("dry", tmp_path / "runtime.json")
    assert "Dry run" in t.click(1, 1) and ex.calls == []


def test_guide_mode_never_acts_but_can_point(tmp_path):
    t, ex = tools(tmp_path, live=True)
    write_mode("guide", tmp_path / "runtime.json")
    out = t.click(1, 1)
    assert "Guide" in out and "highlight" in out and ex.calls == []
    assert t.annotate(1, 1, "여기") == "shown"
