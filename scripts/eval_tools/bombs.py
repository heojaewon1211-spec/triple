"""Files that are made to hurt, given to the released 2.8.1's readers."""
import io, os, sys, time, zipfile, resource, traceback
from pathlib import Path
os.environ["HOME"] = str(Path(sys.argv[1])); os.environ.setdefault("XDG_CONFIG_HOME", sys.argv[1] + "/.config")
D = Path(sys.argv[1]) / "Documents"; D.mkdir(parents=True, exist_ok=True)
from triple import sheets, documents, hangul, slides, pdfs
LAUGH = '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "ha">' + "".join(f'<!ENTITY {chr(98 + i)} "{("&" + chr(97 + i) + ";") * 10}">' for i in range(9)) + ']>'
def z(name, parts, big=()):
    with zipfile.ZipFile(D / name, "w", zipfile.ZIP_DEFLATED) as f:
        for n, t in parts.items(): f.writestr(n, t)
        for n, head, tail, mb in big:
            with f.open(n, "w", force_zip64=True) as o:
                o.write(head)
                for _ in range(mb): o.write(b" " * 2**20)
                o.write(tail)
CT = '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'
R = '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/%s" Target="%s"/></Relationships>'
base = {"[Content_Types].xml": CT, "_rels/.rels": R % ("officeDocument", "xl/workbook.xml"), "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="s" sheetId="1" r:id="rId1"/></sheets></workbook>', "xl/_rels/workbook.xml.rels": R % ("worksheet", "worksheets/sheet1.xml")}
WS = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>%s</t></is></c></row></sheetData></worksheet>'
z("laugh.xlsx", {**base, "xl/worksheets/sheet1.xml": LAUGH + WS % "&j;"})
z("bomb.xlsx", base, [("xl/worksheets/sheet1.xml", (WS % "x")[:-12].encode(), b"</worksheet>", 1500)])
HX = {"mimetype": "application/hwp+zip", "Contents/content.hpf": "<x/>"}
z("laugh.hwpx", {**HX, "Contents/section0.xml": LAUGH + '<hs:sec xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"><hp:p><hp:run><hp:t>&j;</hp:t></hp:run></hp:p></hs:sec>'})
z("bomb.hwpx", HX, [("Contents/section0.xml", b'<hs:sec xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section">', b"</hs:sec>", 1500)])
import docx, pptx
d = docx.Document(); d.add_paragraph("PLACE"); b = io.BytesIO(); d.save(b)
def swap(src, part, fn, name):
    i = zipfile.ZipFile(io.BytesIO(src)); z(name, {n: (fn(i.read(n).decode()) if n == part else i.read(n)) for n in i.namelist()})
swap(b.getvalue(), "word/document.xml", lambda t: LAUGH + t.split("?>", 1)[1].replace("PLACE", "&j;"), "laugh.docx")
i = zipfile.ZipFile(b); z("bomb.docx", {n: i.read(n) for n in i.namelist() if n != "word/document.xml"}, [("word/document.xml", i.read("word/document.xml").replace(b"</w:body></w:document>", b"</w:body>"), b"</w:document>", 1500)])
(D / "deep.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[2 0 R]/Count 1>>endobj\ntrailer<</Root 1 0 R/Size 3>>\n%%EOF")
if len(sys.argv) > 2:
    n = sys.argv[2]; resource.setrlimit(resource.RLIMIT_AS, (6 * 2**30, 6 * 2**30)); m = {".xlsx": sheets, ".docx": documents, ".hwpx": documents, ".pdf": documents}[Path(n).suffix]; fn = getattr(m, "read_sheet", None) or getattr(m, "read_document", None) or getattr(m, "read", None)
    t = time.perf_counter()
    try: said = str(fn(str(D / n)))[:140]
    except BaseException as exc: said = f"!! {type(exc).__name__}: {str(exc)[:140]}"
    print(f"{n}: {time.perf_counter() - t:.1f} s, most memory {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**10:.0f} MB -> {said!r}")
