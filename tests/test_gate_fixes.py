"""Known gaps in the safety gate, closed."""
import pytest

from triple.safety import SafetyGate, Verdict


@pytest.mark.parametrize("combo,verdict", [
    ("Super_L+l", Verdict.BLOCK), ("super_r+L", Verdict.BLOCK), ("Win+l", Verdict.BLOCK),
    ("Control_L+Alt_L+Delete", Verdict.BLOCK), ("control_r+shift_l+Escape", Verdict.BLOCK),
    ("Super_L+r", Verdict.CONFIRM), ("Control_L+w", Verdict.CONFIRM), ("Alt_L+F4", Verdict.CONFIRM),
    ("Alt_R+F4", Verdict.CONFIRM), ("shift_r+Delete", Verdict.CONFIRM), ("ctrl+s", Verdict.ALLOW),
])
def test_side_specific_key_names_are_gated_like_the_plain_ones(combo, verdict):
    assert SafetyGate().check("key", {"text": combo}).verdict is verdict


@pytest.mark.parametrize("text", ["format the document", "Format the table nicely", "formatting a report"])
def test_ordinary_words_are_not_disk_formatting(text):
    assert SafetyGate().check("type", {"text": text}).verdict is Verdict.ALLOW


@pytest.mark.parametrize("text", ["format c:", "format D: /q", "diskpart", "FORMAT E: /FS:NTFS"])
def test_real_format_commands_still_ask(text):
    assert SafetyGate().check("type", {"text": text}).verdict is Verdict.CONFIRM


def test_dry_run_rejects_what_live_would_reject():
    from triple.config import Config
    from triple.direct import DirectTools, Runtime
    from triple.guard import Guard
    from test_core import FakeScreen, RecordingOverlay

    t = DirectTools(Config(live=False), lambda c: Runtime(FakeScreen(), None, RecordingOverlay(), Guard()))
    assert "unknown key" in t.press_key("nosuchkey")
    assert "scroll_direction" in t.scroll(1, 1, "sideways")
    assert "Dry run" in t.press_key("ctrl+s")
