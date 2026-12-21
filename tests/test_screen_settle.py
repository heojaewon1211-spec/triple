"""0.2.1: like a live view of the screen, Triple watches until the screen stops changing, then looks."""
from triple.screen import settle, wait_for_change


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def frames(*spans):
    """spans: (value, ms) - the screen shows `value` for that long."""
    def grab(clock):
        t, at = clock.t * 1000, 0
        for value, ms in spans:
            at += ms
            if t < at:
                return value
        return spans[-1][0]
    return grab


def run(fn, grab, **kw):
    c = Clock()
    result = fn(lambda: grab(c), now=c.now, sleep=c.sleep, **kw)
    return result, c.t


def test_a_still_screen_is_read_soon():
    (_, waited), t = run(settle, frames((1, 10_000)))
    assert t <= 0.35  # quiet for 200 ms after a short minimum: sooner than the old fixed 300 ms + margin


def test_a_loading_page_is_waited_for():
    loading = [(i, 120) for i in range(8)] + [(99, 10_000)]  # a new piece every 120 ms until 0.96 s
    (changed, waited), t = run(settle, frames(*loading))
    assert changed and 1.1 <= t <= 1.3  # stops changing at 0.96 s, then 200 ms of quiet


def test_endless_animation_is_capped():
    import itertools
    counter = itertools.count()
    (_, waited), t = run(settle, lambda c: next(counter), max_ms=2000)
    assert 1.9 <= t <= 2.2


def test_wait_for_change_returns_as_soon_as_the_screen_changes_and_settles():
    (changed, waited), t = run(wait_for_change, frames((1, 1500), (2, 10_000)), timeout=10)
    assert changed and 1.5 <= t <= 1.9


def test_wait_for_change_gives_up_at_the_timeout():
    (changed, waited), t = run(wait_for_change, frames((1, 100_000)), timeout=3)
    assert not changed and 2.9 <= t <= 3.2
