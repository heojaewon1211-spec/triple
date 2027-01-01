"""2.9.0: a window that looks in the picture just as it did has its password fields where they were. Whatever looks different is looked through."""
import time
from types import SimpleNamespace as NS

import pytest
from PIL import Image
from test_v281_speed import Found, field, windows

from triple import uia as mod
from triple.screen import Geometry
from triple.uia import uncovered

GEO = Geometry(0, 0, 100, 100, 1.0)


def test_the_parts_of_a_window_that_can_be_seen():
    seen = uncovered([(1, (0, 0, 50, 50), True), (2, (0, 0, 100, 100), True), (3, (10, 10, 40, 40), False), (4, (60, 60, 70, 70), False)])
    assert set(seen) == {1, 2} and seen[1] == [(0, 0, 50, 50)]
    assert sum((c - a) * (d - b) for a, b, c, d in seen[2]) == 7500


@pytest.fixture
def two(monkeypatch):
    """A front window on the left, one behind it on the right, and a clock."""
    now, looks = [100.0], []
    monkeypatch.setattr(mod, "time", NS(monotonic=lambda: now[0], sleep=time.sleep, perf_counter=time.perf_counter))
    fields = {"front": [field("암호", 1, True)], "back": [field("암호", 60, True)]}
    uia, picture = windows(), Image.new("RGB", (100, 100), "white")
    element = lambda name: NS(FindAllBuildCache=lambda *a: looks.append(name) or Found(fields[name]))  # noqa: E731
    parts = [(50, 0, 100, 100)]
    uia._seen_windows = lambda most: [((1, (0, 0, 50, 100)), lambda: element("front"), False, [(0, 0, 50, 100)]), ((2, (40, 0, 100, 100)), lambda: element("back"), False, list(parts))]

    def look(after=0.0, geo=GEO, where=None):
        now[0] += after
        looks.clear()
        found = sorted(r[0] for r in uia._find_passwords(picture=(where or picture, geo)))
        return found, list(looks)
    return NS(look=look, picture=picture, fields=fields, uia=uia, parts=parts)


def settled(two):
    two.look()
    two.look(1.5)
    return two.look(0.1)


def test_nothing_changed_nothing_is_looked_through(two):
    assert settled(two) == ([1, 60], [])


def test_a_page_that_has_just_come_is_looked_through_again(two):
    """Its first answer can be empty while its fields are still being made."""
    two.fields["front"] = []
    assert two.look() == ([60], ["front", "back"])
    two.fields["front"] = [field("암호", 1, True)]
    assert two.look(0.1)[0] == [1, 60]


@pytest.mark.parametrize("where,again", [((5, 5), ["front"]), ((80, 80), ["back"])])
def test_what_looks_different_is_looked_through_at_once(two, where, again):
    settled(two)
    two.fields["front"], two.fields["back"] = [field("암호", 7, True)], [field("암호", 77, True)]
    two.picture.putpixel(where, (250, 250, 250))  # one dot, hardly another colour
    found, looks = two.look(0.1)
    assert looks == again and found == ([7, 60] if again == ["front"] else [1, 77])


def test_what_lies_on_it_is_another_windows_matter(two):
    """The front window changes where it lies over the back one: only the front one is looked through."""
    settled(two)
    two.picture.putpixel((45, 5), (0, 0, 0))
    assert two.look(0.1)[1] == ["front"]


def test_it_is_not_believed_for_ever(two):
    settled(two)
    assert two.look(61)[1] == ["front", "back"]


def test_another_monitor_or_a_zoomed_picture_has_its_own(two):
    settled(two)
    assert two.look(0.1, Geometry(0, 0, 50, 50, 2.0))[1] == ["front", "back"]
    assert two.look(0.1)[1] == []  # and the first is still known


def test_without_a_picture_all_is_looked_through(two):
    settled(two)
    two.fields["back"] = [field("암호", 88, True)]
    assert sorted(r[0] for r in two.uia._find_passwords()) == [1, 88]


@pytest.fixture
def browser(monkeypatch):
    """A browser window whose first answer has no fields yet; what was asked of it, in order."""
    now, did = [0.0], []
    monkeypatch.setattr(mod, "time", NS(monotonic=lambda: now[0], sleep=lambda s: (did.append("waits"), now.__setitem__(0, now[0] + s)), perf_counter=time.perf_counter))
    monkeypatch.setattr(mod, "_of_chromium", lambda hwnd: hwnd < 100)
    monkeypatch.setattr(mod, "_hangs", lambda hwnd: False)
    uia, answers = windows(), [[], [field("암호", 1, True)]]
    uia._on_windows = True
    uia.catch_up = lambda hwnd, parts: did.append(("asks the point", hwnd, parts))
    uia._page_tells = lambda window: answers and len(answers) < 2
    page = NS(FindAllBuildCache=lambda *a: did.append("looks") or Found(answers.pop(0) if len(answers) > 1 else answers[0]))
    uia._seen_windows = lambda most: [((7, (0, 0, 50, 100)), lambda: page, False, [(0, 0, 50, 90)])]
    return NS(uia=uia, did=did, answers=answers, now=now)


def test_the_first_answer_of_a_browser_is_not_believed(browser):
    assert [r[0] for r in browser.uia._find_passwords()] == [1]
    assert browser.did == [("asks the point", 7, [(0, 0, 50, 90)]), "looks", "waits", "looks"]
    browser.did.clear()
    assert browser.uia._find_passwords() and browser.did == [("asks the point", 7, [(0, 0, 50, 90)]), "looks"]  # it is awake from then on


@pytest.mark.parametrize("told,seconds", [(False, 1.5), (None, 0.2)])
def test_a_page_that_tells_nothing_is_waited_for_once(browser, told, seconds):
    browser.answers[:] = [[]]
    browser.uia._page_tells = lambda window: told
    assert browser.uia._find_passwords() == [] and seconds <= browser.now[0] < seconds + 0.1
    before = browser.now[0]
    assert browser.uia._find_passwords() == [] and browser.now[0] == before


def test_no_other_window_is_asked_twice(browser):
    browser.uia._seen_windows = lambda most: [((700, (0, 0, 50, 100)), lambda: NS(FindAllBuildCache=lambda *a: browser.did.append("looks") or Found([])), False, [(0, 0, 50, 90)])]
    assert browser.uia._find_passwords() == [] and browser.did == ["looks"]
