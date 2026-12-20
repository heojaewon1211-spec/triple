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
    assert mode_style(live, "listening") == ("듣는 중", PALETTE["live"])
    assert mode_style(live, "transcribing") == ("받아 적는 중", PALETTE["live"])


def test_live_state():
    assert mode_style(False, "live") == ("라이브", PALETTE["live"])
