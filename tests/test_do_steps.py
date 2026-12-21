"""0.2.1: several actions in one call, like Skydive's continuous control: one model turn for
"click the search box, type, press Enter" instead of three, with every safety check per step."""
from triple.direct import STOPPED, DirectTools


class Steps(DirectTools):
    uia = None
    cfg = None

    def __init__(self, live=True, answers=None):
        self.done, self.settled, self._live = [], 0, live
        self.answers = answers or {}

    def is_live(self):
        return self._live

    def settle(self):
        self.settled += 1

    def _do(self, name, *args):
        self.done.append((name, *args))
        return self.answers.get(name, "OK")

    def click(self, x, y, button="left", clicks=1, modifiers=""):
        return self._do("click", x, y)

    def type_text(self, text):
        return self._do("type_text", text)

    def press_key(self, keys, repeat=1):
        return self._do("press_key", keys)


def test_steps_run_in_order_and_wait_for_the_screen_between():
    d = Steps()
    out = d.do_steps([{"action": "click", "x": 10, "y": 20}, {"action": "type_text", "text": "날씨"},
                      {"action": "press_key", "keys": "Return"}])
    assert d.done == [("click", 10, 20), ("type_text", "날씨"), ("press_key", "Return")]
    assert d.settled == 1  # after the click; typing changes little; nothing after the last step
    assert out.count("OK") == 3


def test_a_blocked_step_stops_the_rest():
    d = Steps(answers={"press_key": "Blocked by Triple's safety gate: 'super+l' is never sent."})
    out = d.do_steps([{"action": "press_key", "keys": "super+l"}, {"action": "type_text", "text": "x"}])
    assert d.done == [("press_key", "super+l")] and "not done" in out


def test_esc_esc_stops_the_rest():
    d = Steps(answers={"click": STOPPED})
    out = d.do_steps([{"action": "click", "x": 1, "y": 1}, {"action": "type_text", "text": "x"}])
    assert len(d.done) == 1 and STOPPED in out


def test_bad_steps_are_refused_plainly():
    d = Steps()
    assert d.do_steps([]).startswith("Error")
    assert d.do_steps([{"action": "launch_missiles"}]).count("unknown action") == 1
    assert "Error" in d.do_steps([{"action": "click", "x": 1}])  # y missing
    assert d.do_steps([{"action": "type_text", "text": "a"}] * 21).startswith("Error")


def test_a_preview_does_not_wait_for_the_screen():
    d = Steps(live=False)
    d.do_steps([{"action": "click", "x": 1, "y": 1}, {"action": "click", "x": 2, "y": 2}])
    assert d.settled == 0
