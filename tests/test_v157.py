"""1.5.7: 실제 조작 chosen in Triple's window counts for the ears too, without a card on the screen."""
from test_app import make, until_ended  # noqa: F401 - make is a fixture
from test_bridge import bridge
from test_review_fixes import tools

from triple.ahead import Outcome
from triple.claude_session import TextDelta, TurnEnd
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


def test_back_in_the_preview_nobody_else_can_raise_it(tmp_path):
    t, ex, ov = tools(tmp_path, approve=False)
    b = bridge()[0]
    b.reflex = type("R", (), {"direct": t})()
    b.command("acts on")
    b.command("acts off")
    write_mode("drive", tmp_path / "runtime.json")  # not by the window
    assert "Dry run" in t.click(1, 1) and not ex.calls and not b._may_act()


def test_what_is_noted_for_claude_is_not_shown_as_the_users_words(make):  # noqa: F811
    for out in (Outcome("장보기 적어줘", ["메모장 열기"], [], []), Outcome("장보기 적어줘", [], ["계산기 열기"], []),
                Outcome("장보기 적어줘", [], [], ["계산기 열기"]), Outcome("장보기 적어줘", [], [], [], waiting="메모장")):
        a = make([TextDelta("적었어요."), TurnEnd(True)])
        a.live_talk(True)
        said = "메모장 열고 장보기 적어줘"
        a.ears[0].hear({"event": "heard", "text": said + out.note, "said": said, "note": out.note})
        began = next(e for e in until_ended(a) if e["type"] == "began")
        assert began["text"] == "메모장 열고 장보기 적어줘"
        assert out.note.strip() and out.note.strip() in a.sessions[0].sent[0]  # Claude still gets it
