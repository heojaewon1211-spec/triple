"""Requests with one meaning that need nobody to look (triple/everyday.py)."""
import time

import pytest

from test_everyday import PC, did
from triple import everyday, files
from triple.apps import Apps
from triple.reflex import Reflex

NOON = time.struct_time((2026, 12, 26, 15, 5, 0, 5, 360, 0))


@pytest.mark.parametrize("text, want", [
    ("세 번째 탭으로 가줘", ("press_key", "ctrl+3", 1)), ("2번 탭 열어줘", ("press_key", "ctrl+2", 1)), ("마지막 탭으로 가줘", ("press_key", "ctrl+9", 1)), ("맨 앞 탭으로 가줘", ("press_key", "ctrl+1", 1)),
    ("탭 두 개 닫아줘", ("press_key", "ctrl+w", 2)), ("쭉 내려줘", ("scroll_front", "down", 15, (0, 0))), ("살짝만 올려줘", None), ("한 칸만 내려줘", ("scroll_front", "down", 2, (0, 0))),
    ("페이지 다운", ("press_key", "Page_Down", 1)), ("한 화면 올려줘", ("press_key", "Page_Up", 1)), ("화면 밝기 올려줘", ("set_brightness", "+")), ("밝기 70으로 해줘", ("set_brightness", 70)),
    ("화면 좀 어둡게 해줘", ("set_brightness", "-")), ("밝기 최대로 해줘", ("set_brightness", 100)), ("노트북 화면 밝기 좀 낮춰줘", ("set_brightness", "-")), ("방금 받은 파일 열어줘", ("open_file", "", "다운로드")),
    ("다운로드 폴더에서 계약서 열어줘", ("open_file", "계약서", "다운로드")), ("바탕화면에 있는 회의록 좀 열어 줄래?", ("open_file", "회의록", "바탕화면")), ("보고서.pdf 열어줘", ("open_file", "보고서.pdf", "")),
    ("예산안 파일 열어줘", ("open_file", "예산안", "")), ("오늘 날씨 검색해줘", ("search_somewhere", "오늘 날씨")), ("비행기 표 좀 검색해 줄래?", ("search_somewhere", "비행기 표")),
    ("아이유 검색해줘", ("search_somewhere", "아이유")), ("창 다 내려줘", ("press_key", "super+d", 1))])
def test_done_at_once(text, want):
    assert did(text) == ([want] if want else [])


@pytest.mark.parametrize("text", ["이 파일 열어줘", "그 파일 열어줘", "어제 만든 파일 열어줘", "naver.com 열어줘", "내 메일 검색해줘", "이거 검색해줘", "김민수한테 온 메일 검색해줘", "아까 그 파일 열어줘",
                                  "파일 열어줘", "밝기 300으로 해줘", "탭 다 닫아줘", "세 번째 거 눌러줘", "검색해줘", "열심히 검색하고 정리해줘", "첨부 파일 열어줘", "첨부된 파일 열어줘",
                                  "다운로드 폴더에 있는 사진 다 열어줘", "오늘 일정 검색해줘", "010-1234-5678 검색해줘", "사진 밝기 올려줘", "노트북 검색하는 법 알려줘"])
def test_what_has_to_be_looked_at_is_claudes(text):
    assert not [d for d in did(text) if d[0] in ("open_file", "search_somewhere", "set_brightness", "press_key")]


def test_no_tab_is_changed_where_there_are_none():
    assert did("세 번째 탭으로 가줘", front="hwp.exe") == [] and did("탭 두 개 닫아줘", front="excel.exe") == []


@pytest.mark.parametrize("text, told", [("지금 몇 시야?", "오후 3시 5분이에요"), ("몇 시지", "오후 3시 5분이에요"), ("지금 몇 시인지 알려줘", "오후 3시 5분이에요"), ("지금 뉴욕 몇 시야", None), ("오늘 날짜로 써줘", None), ("오늘 요일 좀 알려줘", "2026년 12월 26일 토요일이에요"), ("지금 시간 알려줘", "오후 3시 5분이에요"), ("오늘 며칠이야?", "2026년 12월 26일 토요일이에요"),
                                        ("오늘 무슨 요일이야", "2026년 12월 26일 토요일이에요"), ("오늘 날짜 알려줘", "2026년 12월 26일 토요일이에요"), ("회의 몇 시야", None), ("영화 시간 알려줘", None),
                                        ("오늘 회의 며칠이야", None), ("시간", None), ("오늘", None)])
def test_the_clock(text, told):
    assert everyday.clock(text.strip("?"), NOON) == told


def test_the_time_needs_no_claude():
    said = Reflex(PC(), (0, 0), skills=lambda: type("S", (), {"all": lambda s: []})())("지금 몇 시야?")
    assert said and "시" in said and said.endswith("이에요")


@pytest.fixture
def home(tmp_path, monkeypatch):
    for f in ("Desktop/회의록.txt", "Documents/일/보고서 최종.docx", "Documents/보고서_초안.docx", "Downloads/계약서.pdf", "Downloads/새 파일.crdownload", "Downloads/~$계약서.docx", "Documents/예산안.xlsx"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    return tmp_path


def test_a_file_by_its_name(home):
    assert files.find("회의록", home=home).name == "회의록.txt" and files.find("계약서", "다운로드", home).name == "계약서.pdf"
    assert files.find("보고서최종", home=home).name == "보고서 최종.docx" and files.find("예산안.xlsx", home=home).name == "예산안.xlsx"
    assert files.find("", "다운로드", home).name == "계약서.pdf"  # not what is still coming down, nor Word's own
    for name, place in (("보고서", ""), ("영수증", ""), ("회의록", "다운로드")):
        with pytest.raises(ValueError):
            files.find(name, place, home)


def test_a_page_of_the_settings():
    a = Apps()
    a._use({"설정": "s", "Chrome": "c"})
    assert a.find("블루투스 설정")[1] == "ms-settings:bluetooth" and a.find("윈도우 업데이트")[1] == "ms-settings:windowsupdate" and a.find("와이파이 설정")[1] == "ms-settings:network-wifi"
    assert a.find("화면 설정")[1] == "ms-settings:display" and a.find("설정")[1].endswith("\\s") and a.find("크롬 설정") is None and a.find("계정 설정") is None


def test_a_pc_without_a_screen_of_its_own_says_so():
    with pytest.raises(OSError):
        everyday.set_brightness("+")
