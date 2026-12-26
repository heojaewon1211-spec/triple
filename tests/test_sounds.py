"""Programs called by how their name sounds, and buttons in the language of this PC."""
import pytest

from triple.apps import Apps
from triple.sounds import alike
from triple.uia import Element
from test_uia import FakeUIA, tools

START = {"Discord": "d", "CapCut": "cc", "LINE": "l", "OneDrive": "od", "OBS Studio (64bit)": "obs", "Notepad++": "npp", "GitHub Desktop": "gh", "Steam": "s",
         "Adobe Photoshop 2025": "ps", "Adobe Premiere Pro 2025": "pp", "Visual Studio Code": "code", "한쇼 2022": "show", "메모장": "n", "사진": "ph", "시계": "ck", "Zoom Workplace": "z"}


def apps():
    a = Apps()
    a._use(dict(START))
    return a


@pytest.mark.parametrize("said, key", [
    ("디스코드", "d"), ("캡컷", "cc"), ("라인", "l"), ("원드라이브", "od"), ("오비에스", "obs"), ("노트패드", "n"), ("노트패드 플러스플러스", "npp"), ("깃허브", "gh"), ("스팀", "s"),
    ("포토샵", "ps"), ("프리미어 프로", "pp"), ("비주얼 스튜디오 코드", "code"), ("한쇼", "show"), ("photos", "ph"), ("clock", "ck"), ("줌", "z")])
def test_a_program_by_its_sound(said, key):
    assert apps().find(said)[1].endswith("\\" + key)


@pytest.mark.parametrize("said", ["오늘", "로그인", "저장", "학교", "노래", "보고서", "엄마", "프린터", "선생님", "친구"])
def test_an_everyday_word_is_no_program(said):
    assert apps().find(said) is None


def test_two_that_sound_alike_are_not_guessed():
    a = Apps()
    a._use({"Slack": "1", "Slag": "2"})
    assert alike("슬랙", "Slack") and (a.find("슬랙") is None or a.find("슬랙")[1].endswith("1"))


@pytest.mark.parametrize("said, there, pressed", [
    ("OK", ["확인", "취소"], ["확인"]), ("확인", ["OK", "Cancel"], ["OK"]), ("취소", ["OK", "Cancel"], ["Cancel"]), ("예", ["Yes", "No"], ["Yes"]), ("예", ["예(Y)", "아니요(N)"], ["예(Y)"]),
    ("OK", ["Facebook"], []), ("네", ["네이버"], []), ("예", ["예약 내역"], []), ("OK", ["Facebook", "확인"], ["확인"]), ("no", ["Notes"], []), ("예", ["예, 볼게요"], ["예, 볼게요"]),
    ("확인", ["비밀번호 확인란", "OK"], ["OK"])])
def test_the_buttons_of_a_question_in_the_language_of_this_pc(tmp_path, said, there, pressed):
    uia = FakeUIA([Element(n, "Button", (10, 20 * i, 90, 20 * i + 15)) for i, n in enumerate(there)])
    t, _ = tools(tmp_path, uia)
    t.press_element(said)
    assert uia.invoked == pressed


def test_a_letter_alone_is_what_the_korean_keyboard_would_turn_into_hangul():
    pytest.importorskip("pynput.keyboard")
    from triple.actions import _is_a_letter, parse_combo

    assert [k for k in ("r", "shift+R", "ctrl+r", "alt+r", "Return", "1", "shift+Tab", "super+r") if _is_a_letter(parse_combo(k))] == ["r", "shift+R"]
