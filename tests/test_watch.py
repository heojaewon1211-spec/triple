"""0.2.4: Triple watches the screen continuously, like a video: when and where it changed, with the key
frames, so Claude learns what happened while it was thinking and needs fewer screenshots."""
from PIL import Image, ImageDraw

from triple.watch import ScreenWatcher


def frame(boxes=(), size=(160, 90)):
    img = Image.new("L", size, 230)
    d = ImageDraw.Draw(img)
    for b in boxes:
        d.rectangle(b, fill=20)
    return img


class Script:
    """A screen that shows each picture for a number of ticks."""

    def __init__(self, *spans):
        self.frames = [f for f, n in spans for _ in range(n)]
        self.i = 0

    def small(self):
        f = self.frames[min(self.i, len(self.frames) - 1)]
        self.i += 1
        return f


def run(script, ticks, **kw):
    t = {"now": 0.0}
    fulls = []
    w = ScreenWatcher(grab_small=script.small, grab_full=lambda: fulls.append(t["now"]) or Image.new("RGB", (640, 360)),
                      scale=4, clock=lambda: t["now"], **kw)
    for _ in range(ticks):
        w.tick()
        t["now"] += 0.2
    return w, fulls


def test_a_still_screen_records_nothing():
    w, fulls = run(Script((frame(), 20)), 20)
    assert w.events_since(0) == [] and fulls == []


def test_a_change_is_one_event_from_start_to_settle_with_its_place():
    menu = frame([(40, 20, 80, 60)])
    w, fulls = run(Script((frame(), 5), (frame([(40, 20, 60, 40)]), 1), (menu, 10)), 16)
    events = w.events_since(0)
    assert len(events) == 1
    e = events[0]
    assert e.settled_at is not None and e.settled_at > e.started_at
    x0, y0, x1, y1 = e.box  # in full-size pixels: four times the small frame's
    assert x0 <= 160 and y0 <= 80 and x1 >= 320 and y1 >= 240
    assert len(e.frames) == 2 and len(fulls) == 2  # the start and the settled screen, nothing else


def test_events_since_a_moment_and_a_short_note():
    w, _ = run(Script((frame(), 3), (frame([(0, 0, 50, 50)]), 8), (frame([(100, 50, 150, 80)]), 8)), 19)
    assert len(w.events_since(0)) == 2
    later = w.events_since(w.events_since(0)[0].settled_at)
    assert len(later) == 1
    note = w.note(w.events_since(0), now=10.0)
    assert "2" in note and "changed" in note


def test_only_the_last_few_events_are_kept():
    spans = []
    for i in range(30):
        spans += [(frame([(i * 5, 0, i * 5 + 4, 4)]), 3)]
    w, _ = run(Script(*spans), 90, keep=6)
    assert len(w.events_since(-1)) <= 6


def test_the_latest_small_frame_is_kept_for_comparison():
    w, _ = run(Script((frame(), 3)), 3)
    assert w.latest_small() is not None
