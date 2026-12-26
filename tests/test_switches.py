"""2.8.0: switches of Windows and its desktop without a settings window (triple/switches.py)."""
import pytest

from test_everyday import PC, did
from triple import switches
from triple.reflex import Reflex


@pytest.mark.parametrize("text, want", [
    ("와이파이 꺼줘", ("switch_radio", "wifi", False)), ("블루투스 좀 켜 줄래?", ("switch_radio", "bluetooth", True)), ("다크 모드 켜줘", ("dark_mode", True)), ("다크모드로 바꿔줘", ("dark_mode", True)),
    ("밝은 모드로 해줘", ("dark_mode", False)), ("다크 모드 꺼줘", ("dark_mode", False)), ("크롬이랑 엑셀 나란히 놔줘", ("side_by_side", "크롬", "엑셀")), ("창 두 개 나란히 놔줘", ("side_by_side", "", "")),
    ("엑셀은 오른쪽에 두고 크롬은 왼쪽에 놔줘", ("side_by_side", "크롬", "엑셀")), ("바탕화면에 회의록 폴더 만들어줘", ("make_folder", "회의록", "바탕화면")),
    ("문서에 여행이라는 폴더 하나 만들어줘", ("make_folder", "여행", "문서"))])
def test_done_at_once(text, want):
    assert did(text) == [want]


def test_a_new_folder_where_the_user_is():
    assert did("새 폴더 만들어줘", front="explorer.exe") == [("press_key", "ctrl+shift+n", 1)] and did("새 폴더 만들어줘") == []


@pytest.mark.parametrize("text", ["와이파이 비밀번호 알려줘", "와이파이 연결해줘", "블루투스 이어폰 연결해줘", "다크 모드가 뭐야", "표랑 그림 나란히 놔줘", "사진 두 장 나란히 놔줘", "바탕화면에 날짜별 폴더 만들어줘",
                                  "바탕화면에 폴더 만들어줘", "와이파이 왜 꺼졌어", "왼쪽에 놔줘", "이거랑 저거 나란히 놔줘"])
def test_what_needs_a_look_is_claudes(text):
    assert not [d for d in did(text) if d[0] in ("switch_radio", "dark_mode", "side_by_side", "make_folder")]


def test_is_it_on():
    class Asked(PC):
        def switch_radio(self, kind, on=None):
            return "와이파이 is on" if kind == "wifi" else "Error: this PC has no Bluetooth"

    plan = Reflex(Asked(), (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})()).plan
    assert plan("와이파이 켜져 있어?")[0][0] == "와이파이가 켜져 있어요" and not plan("블루투스 켜져 있어?")


def test_a_folder_is_made_once_and_never_over_a_file(tmp_path):
    (tmp_path / "Desktop").mkdir()
    path, new = switches.make_folder("회의록", "바탕화면", tmp_path)
    assert new and path.is_dir() and switches.make_folder("회의록", "바탕화면", tmp_path) == (path, False)
    (path.parent / "메모").write_text("x")
    for name in ("메모", "a/b", "..", "CON"):
        with pytest.raises(OSError):
            switches.make_folder(name, "바탕화면", tmp_path)
