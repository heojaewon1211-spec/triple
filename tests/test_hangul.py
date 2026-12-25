"""Hangul files (.hwpx), changed without Hangul."""
import zipfile

import pytest

from triple import documents
from triple.hangul import P, Hangul

pytest.importorskip("lxml")  # comes with python-docx, as for Word files

NS = ('xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
      'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"')
LINES = '<hp:linesegarray><hp:lineseg textpos="0" vertpos="0"/></hp:linesegarray>'


def para(inner, style=0):
    return f'<hp:p id="0" paraPrIDRef="{style}" styleIDRef="{style}" pageBreak="0" columnBreak="0" merged="0">{inner}{LINES}</hp:p>'


def run(words, look=0):
    return f'<hp:run charPrIDRef="{look}"><hp:t>{words}</hp:t></hp:run>'


def cell(words, r, c, span=1):
    return (f'<hp:tc><hp:subList>{para(run(words))}</hp:subList><hp:cellAddr colAddr="{c}" rowAddr="{r}"/>'
            f'<hp:cellSpan colSpan="1" rowSpan="{span}"/><hp:cellSz width="100" height="282"/></hp:tc>')


def table(last_span=1):
    rows = "".join(f"<hp:tr>{cell(a, r, 0, last_span if r == 1 else 1)}{cell(b, r, 1)}</hp:tr>"
                   for r, (a, b) in enumerate([("이름", "금액"), ("김", "3000")]))
    return f'<hp:run charPrIDRef="0"><hp:tbl rowCnt="2" colCnt="2"><hp:sz width="200" height="564"/>{rows}</hp:tbl><hp:t/></hp:run>'


def make(path, *paragraphs, more=()):
    first = para('<hp:run charPrIDRef="0"><hp:secPr id=""/></hp:run>' + run("2025년 보고서"), 2)
    body = first + "".join(paragraphs)
    styles = "".join(f'<hh:style id="{i}" type="PARA" name="{n}" paraPrIDRef="{i}" charPrIDRef="{i}"/>'
                     for i, n in enumerate(("바탕글", "본문", "개요 1")))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/hwp+zip", zipfile.ZIP_STORED)
        z.writestr("Contents/header.xml", f"<hh:head {NS}>{styles}</hh:head>")
        z.writestr("Contents/section0.xml", f"<hs:sec {NS}>{body}</hs:sec>")
        z.writestr("Preview/PrvText.txt", "2025년 보고서")
        z.writestr("BinData/image1.png", b"\x89PNG picture")
        for name, data in more:
            z.writestr(name, data)
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr("triple.files.moves_path", lambda: tmp_path / "moves.json")
    (tmp_path / "Documents").mkdir()
    return tmp_path


def change(home, *changes, name="문서/보고서.hwpx"):
    return documents.write(documents.plan(name, list(changes), home=home))


def test_read_and_change(home):
    f = make(home / "Documents" / "보고서.hwpx", para(run("마감은 12월 ", 1) + run("24일입니다", 2)), para(table()), para(run("끝")))
    said = documents.read("문서/보고서.hwpx", home=home).splitlines()
    assert said == ["보고서.hwpx: 4 paragraph(s), 1 table(s)", "#1 [개요 1] 2025년 보고서", "#2 마감은 12월 24일입니다",
                    "table 1:", "  이름 | 금액", "  김 | 3000", "#4 끝"]
    with zipfile.ZipFile(f) as z:
        before = z.read("BinData/image1.png")
    out = change(home, {"replace": "12월 24일", "with": "12월 25일"}, {"paragraph": 1, "text": "2026년 보고서"},
                 {"table": 1, "cell": [2, 2], "text": "5000"}, {"table": 1, "row": ["이", "4000"]},
                 {"add": "새 문단\n둘째 줄", "after": 2}, {"add": "맺음말", "style": "h1"}, {"delete": 4})
    assert out.startswith("7 change(s) in 보고서.hwpx; the file as it was: 보고서 (이전).hwpx")
    assert documents.read("문서/보고서.hwpx", home=home).splitlines() == [
        "보고서.hwpx: 5 paragraph(s), 1 table(s)", "#1 [개요 1] 2026년 보고서", "#2 마감은 12월 25일입니다",
        "#3 새 문단 ⏎ 둘째 줄", "table 1:", "  이름 | 금액", "  김 | 5000", "  이 | 4000", "#5 [개요 1] 맺음말"]
    z = zipfile.ZipFile(f)
    assert z.infolist()[0].filename == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED
    assert z.read("BinData/image1.png") == before and "2026년" in z.read("Preview/PrvText.txt").decode()
    doc = Hangul(f)
    t = doc.tables[0]
    assert (t.get("rowCnt"), t.find(P + "sz").get("height")) == ("3", "846")
    assert [c.find(P + "cellAddr").get("rowAddr") for c in t.findall(P + "tr")[2]] == ["2", "2"]
    looks = [r.get("charPrIDRef") for r in doc.paragraphs[1].findall(P + "run")]
    assert looks == ["1", "2"]  # each piece keeps its look
    # Hangul lays out again what changed, and the paragraph that holds the table; the rest keeps its lines
    assert all(p.find(P + "linesegarray") is None for p in doc.paragraphs)
    assert t.findall(P + "tr")[0][0].find(f"{P}subList/{P}p/{P}linesegarray") is not None


def test_what_did_not_change_stays_byte_for_byte(home):
    f = make(home / "Documents" / "a.hwpx", para(run("하나")))
    with zipfile.ZipFile(f) as z:
        header = z.read("Contents/header.xml")
    change(home, {"replace": "하나", "with": "둘"}, name="문서/a.hwpx")
    assert zipfile.ZipFile(f).read("Contents/header.xml") == header


@pytest.mark.parametrize("bad, why", [
    ({"replace": "없는 말", "with": "x"}, "nowhere"), ({"delete": 1}, "page layout"), ({"delete": 2}, "a table"),
    ({"new_table": [["a"]]}, "not possible"), ({"table": 1, "row": ["a", "b"]}, "joined"), ({"paragraph": 9, "text": "x"}, "no paragraph"),
    ({"paragraph": 3, "text": "x"}, "link"), ({"add": "x", "style": "없는 스타일"}, "no style")])
def test_what_is_refused_changes_nothing(home, bad, why):
    link = '<hp:run charPrIDRef="0"><hp:ctrl><hp:fieldBegin type="HYPERLINK"/></hp:ctrl><hp:t>누리집</hp:t></hp:run>'
    f = make(home / "Documents" / "보고서.hwpx", para(table(last_span=2)), para(link))
    before = f.read_bytes()
    with pytest.raises(ValueError, match=why):
        change(home, bad)
    assert f.read_bytes() == before and not list(f.parent.glob("*이전*")) and not list(f.parent.glob("~*"))


def test_locked_signed_old_and_missing_files(home):
    d = home / "Documents"
    make(d / "암호.hwpx", more=[("META-INF/manifest.xml", "<m><encryption-data/></m>")])
    make(d / "서명.hwpx", more=[("META-INF/signatures.xml", "<s/>")])
    (d / "깨짐.hwpx").write_bytes(b"not a zip")
    for name, why in (("암호", "password"), ("깨짐", "cannot be read")):
        with pytest.raises(ValueError, match=why):
            documents.read(f"문서/{name}.hwpx", home=home)
    with pytest.raises(ValueError, match="signature"):
        change(home, {"add": "x"}, name="문서/서명.hwpx")
    with pytest.raises(ValueError, match="made as .docx"):
        change(home, {"add": "x"}, name="문서/새.hwpx")
    with pytest.raises(ValueError, match="hwp as .hwpx"):
        documents.read("문서/옛날.hwp", home=home)
