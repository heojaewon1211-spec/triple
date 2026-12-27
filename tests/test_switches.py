"""2.8.0: switches of Windows and its desktop without a settings window (triple/switches.py)."""
import pytest

from test_everyday import PC, did
from test_fast_paths import desk  # noqa: F401
from triple import switches
from triple.reflex import Reflex


@pytest.mark.parametrize("text, want", [
    ("와이파이 꺼줘", ("switch_radio", "wifi", False)), ("블루투스 좀 켜 줄래?", ("switch_radio", "bluetooth", True)), ("다크 모드 켜줘", ("dark_mode", True)), ("다크모드로 바꿔줘", ("dark_mode", True)),
    ("밝은 모드로 해줘", ("dark_mode", False)), ("다크 모드 꺼줘", ("dark_mode", False)), ("크롬이랑 엑셀 나란히 놔줘", ("side_by_side", "크롬", "엑셀")), ("창 두 개 나란히 놔줘", ("side_by_side", "", "")),
    ("엑셀은 오른쪽에 두고 크롬은 왼쪽에 놔줘", ("side_by_side", "크롬", "엑셀")), ("바탕화면에 회의록 폴더 만들어줘", ("make_folder", "회의록", "바탕화면")),
    ("문서에 여행이라는 폴더 하나 만들어줘", ("make_folder", "여행", "문서")), ("컴퓨터 꺼줘", ("power", "off")), ("노트북 종료해줘", ("power", "off")), ("컴퓨터 다시 시작해줘", ("power", "restart")), ("재부팅해줘", None),
    ("절전 모드로 해줘", ("power", "sleep")), ("화면만 꺼줘", ("power", "screen")), ("컴퓨터 잠가줘", ("power", "lock")), ("휴지통 비워줘", ("power", "bin")), ("찾기 열어줘", ("press_key", "ctrl+f", 1))])
def test_done_at_once(text, want):
    assert did(text) == ([want] if want else [])


def test_a_new_folder_where_the_user_is():
    assert did("새 폴더 만들어줘", front="explorer.exe") == [("press_key", "ctrl+shift+n", 1)] and did("새 폴더 만들어줘") == []


@pytest.mark.parametrize("text", ["와이파이 비밀번호 알려줘", "와이파이 연결해줘", "블루투스 이어폰 연결해줘", "다크 모드가 뭐야", "표랑 그림 나란히 놔줘", "사진 두 장 나란히 놔줘", "바탕화면에 날짜별 폴더 만들어줘",
                                  "바탕화면에 폴더 만들어줘", "와이파이 왜 꺼졌어", "왼쪽에 놔줘", "이거랑 저거 나란히 놔줘", "컴퓨터 10시에 꺼줘", "컴퓨터가 왜 꺼졌어", "컴퓨터 끄지 마", "화면 꺼지는 시간 바꿔줘", "휴지통에서 보고서 찾아줘", "크롬 다시 시작해줘", "카메라 화면 꺼줘"])
def test_what_needs_a_look_is_claudes(text):
    assert not [d for d in did(text) if d[0] in ("switch_radio", "dark_mode", "side_by_side", "make_folder", "power")]


@pytest.mark.parametrize("kind, asks", [("off", True), ("restart", True), ("bin", True), ("sleep", False), ("screen", False), ("lock", False)])
def test_the_pc_is_not_put_off_without_a_yes(desk, monkeypatch, kind, asks):  # noqa: F811
    t, _, _, _ = desk()
    turned, asked, yes = [], [], [False]
    monkeypatch.setattr(switches, "turn_power", turned.append)
    monkeypatch.setattr(switches, "in_the_bin", lambda: (3, 5 * 1024 ** 2))
    monkeypatch.setattr(t, "_ask_user", lambda card, *a, **k: asked.append(card) or yes[0])
    t.power(kind)
    assert bool(asked) == asks and turned == ([] if asks else [kind])
    yes[0] = True
    assert t.power(kind).endswith("done") and turned[-1] == kind and (kind != "bin" or "3개, 5MB" in asked[0])


def test_an_empty_bin_is_not_asked_about(desk, monkeypatch):  # noqa: F811
    t, _, _, _ = desk()
    monkeypatch.setattr(switches, "in_the_bin", lambda: (0, 0))
    monkeypatch.setattr(t, "_ask_user", lambda *a, **k: 1 / 0)
    assert t.power("bin") == "the bin is empty already"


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
