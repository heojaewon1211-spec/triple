"""2.10.0: what is asked of the screen after an action is asked while the screen has to stay still for a moment, and holds only when it did."""
import threading
import time
from types import SimpleNamespace as N

from triple.config import Config
from triple.direct import DirectTools, aside
from triple.screen import settle


class Screen:
    """Frames by time: [(from second, what is seen)]."""
    changed = False

    def __init__(self, *frames):
        self.frames, self.begun = frames, time.monotonic()

    def frame(self):
        t = time.monotonic() - self.begun
        raw = [f for at, f in self.frames if at <= t][-1]
        return N(size=(1, 1), raw=raw)

    def signature(self, frame=None):
        return (frame or self.frame()).raw[:1]

    def what_changed(self, a, b):
        return "none" if a.raw[:1] == b.raw[:1] else None


def tools(*frames):
    t = DirectTools(Config(live=True), runtime_factory=lambda cfg: N(screen=None), uia=None)
    t._rt = N(screen=Screen(*frames))
    return t


def test_it_is_asked_in_the_wait_and_not_after_it():
    t, asked = tools((0, b"a"), (0.1, b"b")), []

    def ask(frame):
        asked.append((time.monotonic(), frame.raw))
        return {"names": aside(lambda: (time.sleep(0.12), "names")[1])}

    last = t.settle(before=N(size=(1, 1), raw=b"a"), meanwhile=ask)
    begun = time.monotonic()
    assert t.meant("names", last) == "names"
    assert time.monotonic() - begun < 0.05
    assert [raw for _, raw in asked] == [b"b"]


def test_nothing_is_asked_when_nothing_came_up():
    t, asked = tools((0, b"a")), []
    last = t.settle(before=N(size=(1, 1), raw=b"a"), meanwhile=lambda f: asked.append(f) or {})
    assert not asked and t.meant("names", last) is None


def test_what_was_asked_before_the_next_change_is_not_used():
    t, asked = tools((0, b"a"), (0.1, b"b"), (0.3, b"c")), []

    def ask(frame):
        asked.append(frame.raw)
        return {"names": aside(lambda: frame.raw)}

    last = t.settle(before=N(size=(1, 1), raw=b"a"), meanwhile=ask)
    assert asked == [b"b", b"c"] and t.meant("names", last) == b"c"
    assert t.meant("names", N(size=(1, 1), raw=b"d")) is None


def test_a_picture_has_to_be_the_same_to_the_last_dot():
    t = tools((0, b"a"), (0.08, b"b|"), (0.2, b"b "))  # a caret blinks: no change for the names, another picture
    last = t.settle(before=N(size=(1, 1), raw=b"a"), meanwhile=lambda f: {"picture": aside(lambda: "drawn"), "names": aside(lambda: "names")})
    assert last.raw == b"b " and t._meanwhile[0].raw == b"b|"
    assert t.meant("names", last) == "names" and t.meant("picture", last, exactly=True) is None


def test_what_goes_wrong_aside_is_asked_again_in_the_open():
    t = tools((0, b"a"), (0.08, b"b"))
    last = t.settle(before=N(size=(1, 1), raw=b"a"), meanwhile=lambda f: {"picture": aside(lambda: 1 / 0)})
    assert t.meant("picture", last, exactly=True) is None


def test_a_page_that_never_rests_is_not_asked_without_end_nor_twice_at_once():
    at_work, most, asked = [0], [0], []
    lock = threading.Lock()

    def look():
        with lock:
            at_work[0] += 1
            most[0] = max(most[0], at_work[0])
        time.sleep(0.1)
        with lock:
            at_work[0] -= 1

    t = tools(*[(i * 0.16, bytes([i])) for i in range(12)])
    t.settle(before=N(size=(1, 1), raw=b"\xff"), meanwhile=lambda f: asked.append(1) or {"names": aside(look)})
    assert len(asked) <= t._MEANWHILE and most[0] == 1


def test_settle_tells_once_for_each_rest():
    now, told = [0.0], []
    looks = iter([b"a", b"a", b"b", b"b", b"b", b"b", b"b", b"b", b"b", b"b"])
    changed, took = settle(lambda: next(looks), now=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s), still=told.append)
    assert told == [False, True] and changed
    assert took < 0.4
