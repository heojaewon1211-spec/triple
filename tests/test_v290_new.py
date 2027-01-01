"""2.9.0: PDFs made out of others, and what was set on the PC taken back."""
import shutil
import sys
from types import SimpleNamespace as NS

import pytest
from test_fast_paths import E, desk  # noqa: F401 - a fixture

pytest.importorskip("pypdf")
from pypdf import PdfReader, PdfWriter  # noqa: E402

from triple import apps, everyday, files, pdfs, switches  # noqa: E402
from triple.reflex import Reflex  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "app"))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setattr(files, "_known", lambda n: tmp_path / files._KOREAN.get(n, n) if n in files._KOREAN or n in files._KOREAN.values() else None)
    (tmp_path / "Documents").mkdir()

    def pdf(name, *widths):
        out = PdfWriter()
        for w in widths:
            out.add_blank_page(w, 100)
        path = tmp_path / "Documents" / name
        out.write(path)
        return path
    return NS(at=tmp_path / "Documents", pdf=pdf)


def wide(path):
    return [int(p.mediabox.width) for p in PdfReader(path).pages]


def test_pages():
    assert pdfs.pages_of("1-3, 7", 9) == [1, 2, 3, 7] and pdfs.pages_of("8-", 9) == [8, 9] and pdfs.pages_of("last", 9) == [9] and pdfs.pages_of("2쪽", 3) == [2] and pdfs.pages_of("1~2쪽", 3) == [1, 2]
    for odd in ("0", "3-2", "10", "x", "", "1--2", "-3"):
        with pytest.raises(ValueError):
            pdfs.pages_of(odd, 9)


def test_new_files_and_the_old_ones_stay(home):
    a, b = home.pdf("a.pdf", 10, 20, 30), home.pdf("b.pdf", 40)
    before = a.read_bytes(), b.read_bytes()
    one, = pdfs.make("merge", [b, a])
    assert wide(one) == [40, 10, 20, 30] and one.name == "b (합침).pdf"
    assert pdfs.make("merge", [b, a])[0].name == "b (합침) (2).pdf"  # never over another
    assert wide(pdfs.make("extract", [a], "3, 1")[0]) == [30, 10]
    assert [wide(p) for p in pdfs.make("split", [a], name="쪽")] == [[10], [20], [30]] and (home.at / "쪽 2쪽.pdf").exists()
    assert [p.rotation for p in PdfReader(pdfs.make("rotate", [a], "2", turn=270)[0]).pages] == [0, 270, 0]
    assert (a.read_bytes(), b.read_bytes()) == before and not list(home.at.glob("~*"))


@pytest.mark.parametrize("kind,count,more", [("merge", 1, {}), ("extract", 1, {}), ("extract", 1, {"pages": "9"}), ("rotate", 1, {"turn": 45}), ("split", 2, {}), ("burn", 1, {}), ("merge", 2, {"name": "../x"}), ("to_pdf", 1, {})])
def test_what_cannot_be_done_is_said(home, kind, count, more):
    with pytest.raises(ValueError):
        pdfs.make(kind, [home.pdf(f"{n}.pdf", 10, 20) for n in range(count)], **more)
    assert len(list(home.at.iterdir())) == count


@pytest.mark.parametrize("said,want", [
    ("계약서.pdf랑 부록.pdf 합쳐줘", {"kind": "merge", "files": ["계약서.pdf", "부록.pdf"]}), ("a.pdf와 b.pdf를 하나로 합쳐 줘", {"kind": "merge", "files": ["a.pdf", "b.pdf"]}),
    ("계약서.pdf 1-3쪽만 뽑아줘", {"kind": "extract", "pages": "1-3"}), ("계약서.pdf에서 2, 5쪽 추출해줘", {"kind": "extract", "pages": "2,5"}), ("a.pdf 1~3페이지 빼줘", {"kind": "extract", "pages": "1-3"}),
    ("계약서.pdf 한 장씩 나눠줘", {"kind": "split"}), ("스캔.pdf 왼쪽으로 돌려줘", {"kind": "rotate", "turn": 270}), ("스캔.pdf 돌려줘", None),
    ("보고서.docx PDF로 바꿔줘", {"kind": "to_pdf", "files": ["보고서.docx"]}), ("계약서.pdf 열어줘", None), ("계약서 합쳐줘", None), ("a.pdf 요약해서 b.pdf랑 비교해줘", None)])
def test_words_for_it(said, want):
    got = pdfs.asked(said)
    assert (got is None) == (want is None) and (want is None or want.items() <= got.items())


def test_said_done_and_taken_back(home, desk):  # noqa: F811
    home.pdf("계약서.pdf", 10, 20, 30)
    d, *_ = desk(E("x", "Text"))
    r = Reflex(d, (0, 0))
    label, do = r._everyday("계약서.pdf 한 장씩 나눠줘")
    assert do().startswith("made ") and len(list(home.at.iterdir())) == 4
    (home.at / "계약서 1쪽.pdf").write_bytes(b"mine now")
    assert "put back 2 file(s); 1 could not go back" in r._key("ctrl+z", 1)
    assert sorted(p.name for p in home.at.iterdir()) == ["계약서 1쪽.pdf", "계약서.pdf"]


def test_a_whole_request_taken_back(home, monkeypatch):
    a = home.pdf("a.pdf", 1, 2)
    monkeypatch.setattr(files, "work_now", lambda: "w1")
    files.keep_new(pdfs.make("split", [a]))
    files.keep_new(pdfs.make("rotate", [a]))
    assert files.wrote_for("w1") and files.undo_work("w1")[0] == 3 and [p.name for p in home.at.iterdir()] == ["a.pdf"]


@pytest.mark.skipif(not shutil.which("soffice") and sys.platform != "win32", reason="no office program here")
def test_a_word_file_becomes_a_pdf(home):
    docx = pytest.importorskip("docx")
    doc = docx.Document()
    doc.add_paragraph("Hello there")
    doc.save(home.at / "글.docx")
    try:
        made, = pdfs.make("to_pdf", [home.at / "글.docx"])
    except ValueError as exc:
        pytest.skip(str(exc))
    assert "Hello there" in PdfReader(made).pages[0].extract_text() and made.name == "글.pdf"


# what was set on the PC -----------------------------------------------------------------------------------
@pytest.fixture
def pc(monkeypatch, desk):  # noqa: F811
    now = {"light": 60, "wifi": "on", "look": {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 0}, "place": {7: b"was"}, "open": True}
    monkeypatch.setattr(everyday, "_brightness", lambda: now["light"])

    def bright(to):
        if now["light"] == "stuck":
            raise OSError("no answer")
        now["light"] = to
        return to
    monkeypatch.setattr(everyday, "set_brightness", bright)
    monkeypatch.setattr(switches, "turn_radio", lambda kind, on: now.update(wifi="on" if on else "off") or now["wifi"] if on is not None else now["wifi"])
    monkeypatch.setattr(switches, "light_now", lambda: dict(now["look"]))
    monkeypatch.setattr(switches, "turn_dark", lambda on, exactly=None: now.update(look=exactly or dict.fromkeys(now["look"], int(not on))))
    monkeypatch.setattr(apps, "windows_called", lambda name: [7])
    monkeypatch.setattr(apps, "is_own", lambda h: False)
    monkeypatch.setattr(apps, "visible_windows", lambda: {7: "메모장"})
    monkeypatch.setattr(apps, "placement", lambda h: now["place"][h])
    monkeypatch.setattr(apps, "show_as", lambda h, way: now["place"].update({h: way.encode()}))
    monkeypatch.setattr(apps, "put_back", lambda places: now["place"].update(places) or "OK, as before" if now["open"] else "Error: the window is closed by now")
    d, *_ = desk(E("x", "Text"))
    return now, d, Reflex(d, (0, 0))


def test_settings_are_taken_back_by_the_same_words(pc):
    now, d, r = pc
    was = {k: dict(v) if isinstance(v, dict) else v for k, v in now.items()}
    for do in (lambda: d.set_brightness(20), lambda: d.switch_radio("wifi", False), lambda: d.dark_mode(True), lambda: d.window_state("메모장", "min")):
        do()
        assert now != was
        assert "Error" not in r._key("ctrl+z", 1) and now == was
        assert not d.undoes_the_pc()


def test_a_closed_window_is_said_and_the_key_goes_to_the_program_afterwards(pc):
    now, d, r = pc
    d.window_state("메모장", "max")
    now["open"] = False
    assert r._key("ctrl+z", 1) == "Error: the window is closed by now"
    d.switch_radio("wifi", True)  # it was on already
    assert not d.undoes_the_pc()
    d.set_brightness(5)
    d.press_key("a")
    assert not d.undoes_the_pc()


def test_windows_refuses(pc):
    now, d, r = pc
    d.set_brightness(20)
    now["light"] = "stuck"
    assert r._key("ctrl+z", 1).startswith("Error: it could not be taken back")
