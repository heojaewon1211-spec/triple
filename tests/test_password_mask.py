"""0.2.2: password fields are found by Windows itself (FindAll), every one of them, not the first 300
elements of each window: a password box low on a long web page was missed."""
from PIL import Image

from triple.config import Config
from triple.screen import Geometry
from triple.uia import privacy_mask


class Complete:
    """A backend that finds every password field directly."""

    def __init__(self, rects):
        self.rects, self.walked = rects, False

    def password_rects(self):
        return self.rects

    def elements_in_windows(self):
        self.walked = True
        return []


def test_every_password_field_found_by_windows_is_blacked_out():
    img = Image.new("RGB", (200, 100), (255, 255, 255))
    uia = Complete([(10, 10, 50, 30), (100, 80, 190, 95)])
    out = privacy_mask(img, Geometry(0, 0, 200, 100, 1.0), Config(mask_passwords=True), uia)
    assert out.getpixel((20, 20)) == (0, 0, 0) and out.getpixel((150, 90)) == (0, 0, 0)
    assert out.getpixel((70, 50)) == (255, 255, 255) and not uia.walked


def test_when_the_direct_search_fails_nothing_is_shown():
    class Broken(Complete):
        def password_rects(self):
            raise RuntimeError("UI Automation is busy")

    img = Image.new("RGB", (10, 10), (255, 255, 255))
    out = privacy_mask(img, Geometry(0, 0, 10, 10, 1.0), Config(mask_passwords=True), Broken([]))
    assert out.getpixel((5, 5)) == (0, 0, 0)  # fails closed
