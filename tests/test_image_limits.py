"""Screenshots stay within what Claude sees unresized (Claude 4.7 and later: long edge 2576 px and at most
4784 visual tokens, a token per 28x28 tile), so Claude's coordinates match Triple's pixels exactly.
A 2576-wide 16:10 picture would be 5336 tokens: silently shrunk by the API, every click shifted."""
import math

import pytest

from triple.screen import compute_scale


def tokens(w, h):
    return math.ceil(w / 28) * math.ceil(h / 28)


@pytest.mark.parametrize("screen", [(1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600), (3840, 2160),
                                    (3440, 1440), (1366, 768), (2880, 1800), (1080, 1920)])
@pytest.mark.parametrize("long_edge", [1280, 1920, 2576])
def test_never_over_the_limits(screen, long_edge):
    w, h = screen
    s = compute_scale(w, h, long_edge)
    sw, sh = round(w * s), round(h * s)
    assert max(sw, sh) <= min(long_edge, 2576)
    assert tokens(sw, sh) <= 4784, (sw, sh, tokens(sw, sh))


def test_small_screens_are_left_alone():
    assert compute_scale(1920, 1080, 1920) == 1.0
    assert compute_scale(1366, 768, 1920) == 1.0
