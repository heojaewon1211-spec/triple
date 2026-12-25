"""1.5.7: 실제 조작 chosen in Triple's window counts for the ears too, without a card on the screen."""
from test_app import make  # noqa: F401 - a fixture
from test_bridge import bridge
from test_review_fixes import tools

from triple.runtime import read_mode, write_mode


def test_the_window_tells_the_ears_what_the_user_chose(make):  # noqa: F811
    a = make([])
    a.set_mode(True)
    a.live_talk(True)
    ears = a.ears[0]
    assert ears.told == ["acts on", "talk on"] and read_mode(a._mode_path) == "drive"
    a.set_mode(False)  # in the middle of the talk
    assert ears.told[-1] == "acts off" and read_mode(a._mode_path) == "dry"


def test_the_ears_act_at_once_then_and_do_not_ask(tmp_path):
    t, ex, ov = tools(tmp_path, approve=False)
    b = bridge()[0]
    b.reflex = type("R", (), {"direct": t})()
    write_mode("drive", tmp_path / "runtime.json")
    b.command("acts on")
    assert t.click(1, 1) == "OK" and ov.confirms == [] and read_mode(tmp_path / "runtime.json") == "drive"


def test_back_in_the_preview_another_way_up_asks_again(tmp_path):
    t, ex, ov = tools(tmp_path, approve=False)
    b = bridge()[0]
    b.reflex = type("R", (), {"direct": t})()
    b.command("acts on")
    b.command("acts off")
    write_mode("drive", tmp_path / "runtime.json")  # not by the window
    assert "Dry run" in t.click(1, 1) and ov.confirms
