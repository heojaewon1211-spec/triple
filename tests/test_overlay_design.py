import math

import pytest

from triple.overlay import PALETTE, action_words, mode_style, rounded_rect, triad


@pytest.mark.parametrize("label,word,dry", [
    ("left_click", "클릭", False),
    ("dry run: left_click", "클릭", True),
    ("double_click", "더블클릭", False),
    ("right_click", "오른쪽 클릭", False),
    ("type", "입력", False),
    ("key", "키 누르기", False),
    ("scroll", "스크롤", False),
    ("left_click_drag", "드래그", False),
    ("dry run: mouse_move", "이동", True),
    ("something_new", "something_new", False),
])
def test_action_words(label, word, dry):
    assert action_words(label) == (word, dry)


@pytest.mark.parametrize("live,state,word,color", [
    (True, "working", "실행 중", "live"),
    (False, "working", "미리보기", "dry"),
    (True, "thinking", "생각 중", "live"),
    (False, "thinking", "미리보기", "dry"),
    (True, "paused", "일시정지", "paused"),
    (False, "paused", "일시정지", "paused"),
    (True, "stopped", "중지됨", "muted"),
    (True, "done", "완료", "done"),
    (True, "error", "오류", "error"),
])
def test_mode_style(live, state, word, color):
    assert mode_style(live, state) == (word, PALETTE[color])


def test_palette_avoids_the_old_accent():
    assert "#d97757" not in {c.lower() for c in PALETTE.values()}


def test_rounded_rect_stays_inside_its_box():
    pts = rounded_rect(10, 20, 110, 60, 12)
    xs, ys = pts[0::2], pts[1::2]
    assert min(xs) >= 10 and max(xs) <= 110 and min(ys) >= 20 and max(ys) <= 60
    assert len(pts) % 2 == 0 and len(pts) >= 16


def test_rounded_rect_clamps_radius_to_half_height():
    pts = rounded_rect(0, 0, 100, 10, 50)
    assert max(pts[1::2]) <= 10


def test_triad_is_an_equilateral_triangle_around_the_center():
    pts = triad(100, 100, 12, 0)
    assert len(pts) == 3
    for x, y in pts:
        assert math.isclose(math.hypot(x - 100, y - 100), 12, abs_tol=1e-6)
    d = [math.dist(pts[i], pts[(i + 1) % 3]) for i in range(3)]
    assert max(d) - min(d) < 1e-6


@pytest.mark.parametrize("live", [True, False])
def test_listening_and_transcribing_are_the_users_turn(live):
    assert mode_style(live, "listening") == ("듣는 중", PALETTE["listen"])
    assert mode_style(live, "transcribing") == ("받아 적는 중", PALETTE["listen"])


def test_live_state():
    assert mode_style(False, "live") == ("라이브", PALETTE["listen"])


def test_hearing_and_acting_have_different_colours():
    """0.1.1: listening to the user is sky blue, acting on the screen stays teal."""
    assert PALETTE["listen"] != PALETTE["live"]
    assert companion_look("listening", live=True)[0] == PALETTE["listen"]
    assert companion_look("working", live=True)[0] == PALETTE["live"]


# the companion -------------------------------------------------------------------------------
from triple.overlay import companion_look, ring_radii, shake_offsets, trail  # noqa: E402


def test_the_companion_looks_different_in_each_state():
    looks = {s: companion_look(s, live=True) for s in
             ("live", "listening", "transcribing", "thinking", "working", "paused", "error", "done")}
    assert looks["paused"][0] == PALETTE["paused"] and looks["error"][0] == PALETTE["error"]
    assert looks["done"][0] == PALETTE["done"] and looks["listening"][1] == "rings"
    assert looks["thinking"][1] == "spin" and looks["done"][1] == "check" and looks["error"][1] == "shake"
    assert companion_look("working", live=False)[0] == PALETTE["dry"]


def test_rings_follow_the_voice():
    quiet, loud = ring_radii(0.0, 0.0), ring_radii(0.5, 0.0)
    assert len(quiet) == 2 and loud[0] > quiet[0]


def test_one_shake_then_still():
    offs = shake_offsets()
    assert offs[-1] == 0 and max(offs) > 0 > min(offs) and len(offs) >= 6


def test_trail_shrinks_behind_the_dots():
    pts = trail([(0, 0), (10, 0), (20, 0), (30, 0)], n=3)
    assert [p[:2] for p in pts] == [(10, 0), (20, 0), (30, 0)]
    radii = [p[2] for p in pts]
    assert radii == sorted(radii)


def test_labels_stay_on_screen():
    from triple.overlay import keep_inside

    assert keep_inside(-30, 10, 100, 40, 1920, 1080) == (0, 10)
    assert keep_inside(1900, 1070, 100, 40, 1920, 1080) == (1820, 1040)
    assert keep_inside(500, 500, 100, 40, 1920, 1080) == (500, 500)


def test_the_pill_puts_a_divider_between_its_parts():
    from triple.overlay import pill_layout

    layout = pill_layout([40, 120, 70])
    assert len(layout["divider_x"]) == 2
    a, b, c = layout["text_x"]
    assert a + 40 < layout["divider_x"][0] < b and b + 120 < layout["divider_x"][1] < c
    assert layout["width"] == c + 70 + 18 and layout["glyph_x"] < a
    assert pill_layout([40])["divider_x"] == []  # no status text yet: just the word
