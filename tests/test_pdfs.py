"""2.8.0: PDFs read as text, page by page (triple/pdfs.py)."""
import pytest

pypdf = pytest.importorskip("pypdf")

from triple import documents, ocr  # noqa: E402


def make(path, pages):
    """A small PDF by hand: `pages` are lists of (x, y, words)."""
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}] >>",
             "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, words in enumerate(pages):
        inside = "BT /F1 11 Tf " + " ".join(f"1 0 0 1 {x} {y} Tm ({w}) Tj" for x, y, w in words) + " ET"
        parts += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>",
                  f"<< /Length {len(inside)} >>\nstream\n{inside}\nendstream"]
    out, places = b"%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += f"{n} 0 obj\n{part}\nendobj\n".encode("latin-1")
    at = len(out)
    out += f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010d} 00000 n \n".encode() for p in places)
    path.write_bytes(out + f"trailer << /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{at}\n%%EOF".encode())


@pytest.fixture
def home(tmp_path):
    (tmp_path / "Downloads").mkdir()
    return tmp_path


def test_page_by_page(home):
    make(home / "Downloads" / "deal.pdf", [[(60, 700, f"Clause {n}. The rent is {n}00 won.")] for n in range(1, 6)])
    said = documents.read("다운로드/deal.pdf", home=home)
    assert said.startswith("deal.pdf: 5 page(s)\npage 1:\nClause 1.") and "page 5:\nClause 5. The rent is 500 won." in said
    assert documents.read("다운로드/deal.pdf", "2-3", home).count("Clause") == 2
    with pytest.raises(ValueError, match="only 5"):
        documents.read("다운로드/deal.pdf", "9", home)


def test_a_long_one_goes_on(home):
    make(home / "Downloads" / "long.pdf", [[(60, 700 - 12 * i, "word " * 12) for i in range(50)] for _ in range(12)])
    said = documents.read("다운로드/long.pdf", home=home)
    assert len(said) < 24000 and '... more; go on with paragraphs "' in said


def test_a_table_keeps_its_columns(home):
    make(home / "Downloads" / "t.pdf", [[(60 + 120 * c, 700 - 20 * r, w) for c in range(3) for r, w in enumerate([f"Kim{r}" if c == 0 else str(r * 10 * c) for r in range(8)])]])
    assert "Kim7 | 70 | 140" in documents.read("다운로드/t.pdf", home=home)


def test_a_scan_is_read_by_windows_or_told(home, monkeypatch):
    from PIL import Image

    Image.new("RGB", (900, 1200), "white").save(home / "Downloads" / "scan.pdf")
    assert "Only pictures, not readable as text: page 1" in documents.read("다운로드/scan.pdf", home=home)
    monkeypatch.setattr(ocr, "read", lambda img: [ocr.Line("임대차 계약서", (0, 0, 10, 10))])
    assert "page 1 (scanned: letters may be wrong):\n임대차 계약서" in documents.read("다운로드/scan.pdf", home=home)


def test_protected_broken_and_never_changed(home):
    make(home / "Downloads" / "a.pdf", [[(60, 700, "secret")]])
    writer = pypdf.PdfWriter(clone_from=str(home / "Downloads" / "a.pdf"))
    writer.encrypt("pw", algorithm="RC4-128")
    writer.write(str(home / "Downloads" / "locked.pdf"))
    (home / "Downloads" / "bad.pdf").write_bytes(b"hello")
    with pytest.raises(ValueError, match="password"):
        documents.read("다운로드/locked.pdf", home=home)
    with pytest.raises(ValueError, match="cannot be read"):
        documents.read("다운로드/bad.pdf", home=home)
    with pytest.raises(ValueError, match="not changed"):
        documents.plan("다운로드/a.pdf", [{"replace": "a", "with": "b"}], home)
