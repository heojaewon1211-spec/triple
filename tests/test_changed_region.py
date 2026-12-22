"""0.2.2: after an action Claude gets only what changed (Skydive-like: less to read, faster answers)."""
from PIL import Image, ImageDraw

from triple.screen import changed_region


def shot(boxes=(), size=(400, 300)):
    img = Image.new("RGB", size, (240, 240, 240))
    d = ImageDraw.Draw(img)
    for b in boxes:
        d.rectangle(b, fill=(20, 20, 20))
    return img


def test_nothing_changed():
    assert changed_region(shot(), shot()) == "none"


def test_a_small_change_gives_its_box_with_a_margin():
    box = changed_region(shot(), shot([(100, 100, 140, 120)]))
    x0, y0, x1, y1 = box
    assert x0 <= 100 and y0 <= 100 and x1 >= 140 and y1 >= 120  # covers the change
    assert (x1 - x0) * (y1 - y0) < 400 * 300 * 0.3  # but far less than the screen
    assert x0 >= 0 and y0 >= 0 and x1 <= 400 and y1 <= 300


def test_a_big_change_asks_for_the_whole_screen():
    assert changed_region(shot(), shot([(0, 0, 399, 299)])) is None


def test_a_blinking_caret_alone_is_not_a_change():
    assert changed_region(shot(), shot([(200, 150, 201, 165)])) == "none"
