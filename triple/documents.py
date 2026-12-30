"""Word and Hangul files without clicking: read what is in them, change the words, fill tables, add paragraphs.

An old .hwp (triple.hwp) is only read. Changed are only .docx and .hwpx (triple.hangul) files inside the user's own folders. One card asks before a file is changed, and a copy of the file as it
was stays beside it, so it can be taken back like a written sheet.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from pathlib import Path

from .files import in_office, keep_write, resolve
from .sheets import _copy_beside

MAX_CHANGES, MAX_READ = 200, 20000
_NEEDS = {"replace": ("with",), "text": ("paragraph",), "cell": ("table", "text"), "row": ("table",), "add": (), "new_table": (),
          "delete": ()}
_STYLES = {"제목": "Title", "큰제목": "Title", "제목1": "Heading 1", "제목2": "Heading 2", "제목3": "Heading 3",
           "글머리": "List Bullet", "번호": "List Number", "본문": "Normal", "title": "Title", "h1": "Heading 1",
           "h2": "Heading 2", "h3": "Heading 3", "bullet": "List Bullet", "number": "List Number", "normal": "Normal"}


def _docx():
    try:
        import docx
    except ImportError:
        raise ValueError('Word files need python-docx: pip install -e ".[windows]"') from None
    return docx


def _file(file: str, home: Path | None) -> Path:
    path = resolve(file, home)
    if path.suffix.lower() == ".hwp":
        raise ValueError(f"{path.name}: an old .hwp can be read here, not changed (save it as .hwpx in Hangul first)")
    if path.suffix.lower() not in (".docx", ".hwpx"):
        if path.suffix.lower() == ".pdf":
            raise ValueError(f"{path.name}: a PDF can be read here, not changed")
        raise ValueError(f"{path.name}: only .docx, .hwpx, .hwp, .pdf and plain text files (save a .doc or .docm as .docx first)")
    return path


def _open(path: Path):
    from .unpacked import check

    check(path)
    try:
        return _docx().Document(str(path))
    except PermissionError:
        raise
    except ValueError as exc:
        raise ValueError(f"{path.name} cannot be read: {exc}") from None
    except Exception as exc:  # noqa: BLE001 - damaged, protected with a password, or not Word at all
        raise ValueError(f"{path.name} cannot be read (damaged, or protected with a password?): {type(exc).__name__}") from None


def _blocks(doc) -> tuple[list, list]:
    """The paragraphs and the tables of the text itself, in their order; the numbers in `read` count from 1."""
    paragraphs, tables = [], []
    for block in doc.iter_inner_content():
        (tables if hasattr(block, "rows") else paragraphs).append(block)
    return paragraphs, tables


TEXT = (".txt", ".md", ".csv", ".tsv", ".log", ".json", ".xml", ".yaml", ".yml", ".ini", ".srt", ".html")


def _text(path: Path) -> str:
    """What an editor would show: Korean files are as often in the old code page as in UTF-8."""
    with path.open("rb") as f:
        data = f.read(4_000_000)
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for code in ("utf-8-sig", "cp949"):
        try:
            return data.decode(code)
        except UnicodeDecodeError as exc:
            if exc.start >= len(data) - 4:  # cut in the middle of a letter
                return data[:exc.start].decode(code)
    if b"\0" in data[:4000]:
        raise ValueError(f"{path.name} is not a text file")
    return data.decode("utf-8", "replace")


def read(file: str, paragraphs: str = "", home: Path | None = None) -> str:
    plain = resolve(file, home)
    is_text, is_pdf, is_old = plain.suffix.lower() in TEXT, plain.suffix.lower() == ".pdf", plain.suffix.lower() == ".hwp"
    path = plain if is_text or is_pdf or is_old else _file(file, home)
    if not path.is_file():
        raise ValueError(f"no such file: {path}")
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d*)\s*)?", str(paragraphs)) if str(paragraphs).strip() else None
    if str(paragraphs).strip() and m is None:
        raise ValueError(f'paragraphs are like "12" or "12-40", not {paragraphs!r}')
    first = int(m.group(1)) if m else 1
    last = (int(m.group(2)) if m.group(2) else 10 ** 9 if m and "-" in str(paragraphs) else first) if m else 10 ** 9
    if is_pdf:
        from . import pdfs

        return pdfs.read(path, first, last)
    if is_text:
        lines, out, size = _text(path).splitlines(), [], 0
        for n, line in enumerate(lines[first - 1:last], first):
            size += len(line) + 1
            if size > MAX_READ:
                out.append(line[:MAX_READ] if not out else "")
                return "\n".join([f"{path.name}: {len(lines)} line(s), from {first}", *out, f'... more; go on with paragraphs "{n + (len(out) == 1)}-"'])
            out.append(line)
        return "\n".join([f"{path.name}: {len(lines)} line(s)" + (f", from {first}" if first > 1 else ""), *out])
    hangul = path.suffix.lower() == ".hwpx"
    if is_old:
        from .hwp import blocks

        old = blocks(path)
        texts, tables = [b for b in old if hasattr(b, "text")], [b for b in old if hasattr(b, "rows")]
    else:
        doc = _hangul(path) if hangul else _open(path)
        texts, tables = (doc.paragraphs, doc.tables) if hangul else _blocks(doc)
    out, size, p, t = [f"{path.name}: {len(texts)} paragraph(s), {len(tables)} table(s)"], 0, 0, 0
    for block in old if is_old else _hangul_lines(doc) if hangul else doc.iter_inner_content():
        if hasattr(block, "rows"):
            t += 1
            if not first <= p + 1 <= last + 1:
                continue
            rows = [f"table {t}:"] + ["  " + " | ".join(" / ".join(c.text.split("\n")) for c in row.cells) for row in block.rows]
            line = "\n".join(rows)
        else:
            p += 1
            if not first <= p <= last or not block.text.strip():
                continue
            style = block.style.name if block.style is not None else "Normal"
            line = f"#{p}{'' if style == 'Normal' else f' [{style}]'} " + block.text.replace("\n", " ⏎ ")
        size += len(line)
        if size > MAX_READ:
            out.append(f'... more; go on with paragraphs "{max(p, 1)}-"')
            break
        out.append(line)
    return "\n".join(out)


def _hangul(path: Path):
    from .hangul import Hangul

    return Hangul(path)


def _hangul_lines(doc):
    """Its paragraphs and tables as `read` writes those of a Word file; a table comes after the paragraph it stands in."""
    from types import SimpleNamespace as Bag

    from . import hangul as h

    for p in doc.paragraphs:
        style = doc.style_of(p)
        yield Bag(text=h.text(p), style=Bag(name="Normal" if style in ("", "바탕글", "본문") else style))
        for table in h._tables(p):
            yield Bag(rows=[Bag(cells=[Bag(text=h.cell_text(c)) for c in row.findall(h.P + "tc")])
                            for row in table.findall(h.P + "tr")])


@dataclass
class Job:
    path: Path
    changes: list
    card: str


def _kind(change: dict) -> str:
    for k in ("replace", "cell", "row", "new_table", "add", "delete", "text"):
        if k in change:
            return k
    raise ValueError(f"not one clear change: {change!r}")


def plan(file: str, changes: list, home: Path | None = None) -> Job:
    path = _file(file, home)
    if not isinstance(changes, list) or not changes or not all(isinstance(c, dict) for c in changes):
        raise ValueError('changes must be a list: [{"replace": "2025년", "with": "2026년"}, {"add": "맺음말", "style": "h1"}]')
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"at most {MAX_CHANGES} changes at once")
    for c in changes:
        kind = _kind(c)
        lacks = [k for k in _NEEDS[kind] if k not in c]
        if lacks:
            raise ValueError(f"{kind} needs {', '.join(lacks)}: {c!r}")
        if kind == "replace" and not str(c["replace"]):
            raise ValueError("replace what?")
        rows = c.get("new_table") if kind == "new_table" else [c["row"]] if kind == "row" else [[1]]
        if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r for r in rows):
            raise ValueError(f'{kind} takes rows like ["이름", "금액"]: {c!r}')
        if kind == "cell" and not (isinstance(c["cell"], list) and len(c["cell"]) == 2):
            raise ValueError(f"cell is [row, column]: {c!r}")
    if path.suffix.lower() == ".hwpx" and not path.exists():
        raise ValueError(f"{path.name} is not there: a new document is made as .docx (Hangul opens it too)")
    gone = sum(_kind(c) == "delete" for c in changes)
    if path.exists() and not in_office(path):
        _made(path, changes)  # what cannot be done is said now, before the user is asked
    said = ", ".join(x for x in (f"{len(changes) - gone}곳 수정" if len(changes) > gone else "", f"문단 {gone}개 지우기" if gone else "") if x)
    return Job(path, changes, f"{path.name}{'' if path.exists() else ' (새 파일)'}\n{said}: 저장할까요?")


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _replace(paragraph, old: str, new: str) -> int:
    """Replace inside a <w:p> even where Word cut the words into pieces; every piece keeps its look."""
    parts = []  # the text elements; None where something else stands between them (a tab, a line break, a picture)
    for run in paragraph.iter(W + "r"):
        if next((a for a in run.iterancestors(W + "p")), None) is not paragraph:
            continue  # in a text box inside this paragraph: that one has its own turn
        for e in run:
            if e.tag == W + "t":
                parts.append(e)
            elif e.tag not in (W + "rPr", W + "lastRenderedPageBreak"):
                parts.append(None)
    count = start = 0
    while True:
        texts = ["\0" if e is None else e.text or "" for e in parts]
        at = "".join(texts).find(old, start)
        if at < 0:
            return count
        pos, end, put = 0, at + len(old), False
        for e, text in zip(parts, texts):
            a, b = at - pos, end - pos
            pos += len(text)
            if b <= 0 or a >= len(text) or e is None:
                continue
            e.text = text[:max(0, a)] + ("" if put else new) + text[min(len(text), b):]
            e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            put = True
        count += 1
        start = at + len(new)


def _set_text(paragraph, text: str) -> None:
    """New words with the look of the first words that were there."""
    runs = paragraph.runs
    if any(r._r.xpath("./w:drawing | ./w:pict | ./w:object") for r in runs):
        raise ValueError("there is a picture in that paragraph: use replace, or it would be lost")
    for e in paragraph._p.xpath("./w:hyperlink | ./w:ins | ./w:fldSimple"):
        paragraph._p.remove(e)
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def _fill(cell, text: str) -> None:
    lines = str(text).replace("\r\n", "\n")
    _set_text(cell.paragraphs[0], lines)
    for p in cell.paragraphs[1:]:
        p._p.getparent().remove(p._p)


def _one(items: list, n, what: str):
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(items):
        raise ValueError(f"there is no {what} {n!r} (1 to {len(items)})")
    return items[n - 1]


def _styled(doc, paragraph, name) -> None:
    if not name:
        return
    want = _STYLES.get(str(name).replace(" ", "").casefold(), str(name))
    try:
        paragraph.style = doc.styles[want]
    except KeyError:
        known = [s.name for s in doc.styles if s.type == 1][:30]
        raise ValueError(f"no style {name!r} in this file: {', '.join(known)}") from None


def _everywhere(doc) -> list:
    """Every <w:p>: the text, tables in tables, text boxes, headers and footers."""
    roots = [doc.element.body]
    for s in doc.sections:
        for part in (s.header, s.footer, s.first_page_header, s.first_page_footer, s.even_page_header, s.even_page_footer):
            if not part.is_linked_to_previous:
                roots.append(part._element)
    return [p for root in roots for p in root.iter(W + "p")]


def _apply(doc, change: dict, paragraphs: list, tables: list, last: dict) -> int:
    kind = _kind(change)
    if kind == "replace":
        found = sum(_replace(p, str(change["replace"]), str(change["with"])) for p in _everywhere(doc))
        if not found:
            raise ValueError(f"{change['replace']!r} is nowhere in this file")
        return found
    if kind == "text":
        p = _one(paragraphs, change["paragraph"], "paragraph")
        _set_text(p, str(change["text"]))
        _styled(doc, p, change.get("style"))
        return 1
    if kind == "delete":
        p = _one(paragraphs, change["delete"], "paragraph")._p
        if p.getparent() is None:
            raise ValueError(f"paragraph {change['delete']} is deleted twice")
        if p.xpath("./w:pPr/w:sectPr"):
            raise ValueError(f"paragraph {change['delete']} ends a section of the page layout: it stays")
        p.getparent().remove(p)
        return 1
    if kind == "cell":
        table, (row, column) = _one(tables, change["table"], "table"), change["cell"]
        _fill(_one(list(_one(list(table.rows), row, "row").cells), column, "column"), change["text"])
        return 1
    if kind == "row":
        table = _one(tables, change["table"], "table")
        if not table.rows:
            raise ValueError("that table has no row to go by")
        new = copy.deepcopy(table.rows[-1]._tr)  # looks like the last one
        table.rows[-1]._tr.addnext(new)
        cells = table.rows[-1].cells
        if len(change["row"]) > len(cells):
            raise ValueError(f"the table has {len(cells)} column(s)")
        for i, cell in enumerate(cells):
            _fill(cell, change["row"][i] if i < len(change["row"]) else "")
        return 1
    after = change.get("after")
    if after is not None:
        before = _one(paragraphs, after, "paragraph")._p
        if before.getparent() is None:
            raise ValueError(f"paragraph {after} was deleted")
        before = last.get(after, before)
    if kind == "add":
        made = doc.add_paragraph(str(change["add"]))
        _styled(doc, made, change.get("style"))
        element = made._p
    else:
        rows = change["new_table"]
        made = doc.add_table(len(rows), max(map(len, rows)))
        try:
            made.style = doc.styles["Table Grid"]
        except KeyError:
            pass
        for cells, row in zip((r.cells for r in made.rows), rows):
            for cell, text in zip(cells, row):
                cell.text = str(text)
        element = made._tbl
    if after is not None:
        before.addnext(element)
        last[after] = element  # the next one after the same paragraph comes below this one
    return 1


def _made(path: Path, changes: list):
    """(the document with the changes in it, how many there were); nothing is saved."""
    there, hangul = path.exists(), path.suffix.lower() == ".hwpx"
    doc = _hangul(path) if hangul else _open(path) if there else _docx().Document()
    if hangul and doc.signed:
        raise ValueError(f"{path.name} has a digital signature, which a change would break; nothing was changed")
    paragraphs, tables = ([], []) if hangul else _blocks(doc)  # the numbers stay those of `read` whatever is added or deleted on the way
    done, last = 0, {}
    for i, change in enumerate(changes, 1):
        try:
            done += doc.apply(change, _kind(change)) if hangul else _apply(doc, change, paragraphs, tables, last)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"change {i}: {exc}; nothing was saved") from None
    return doc, done


def write(job: Job) -> str:
    path = job.path
    if in_office(path):
        raise ValueError(f"{path.name} is open in {'Hangul' if path.suffix.lower() == '.hwpx' else 'Word'}: ask the user to save and close it there, then call this again")
    there, hangul = path.exists(), path.suffix.lower() == ".hwpx"
    doc, done = _made(path, job.changes)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{path.stem}.triple{path.suffix}")
    try:
        doc.save(tmp if hangul else str(tmp))
        kept = _copy_beside(path) if there else None
        try:
            tmp.replace(path)  # whole or not at all
        except OSError:
            if kept is not None:
                kept.unlink(missing_ok=True)
            raise
    except PermissionError:
        raise ValueError(f"{path.name} is in use by another program; nothing was changed") from None
    finally:
        tmp.unlink(missing_ok=True)
    keep_write(path, kept)
    return f"{done} change(s) in {path.name}" + (f"; the file as it was: {kept.name}" if kept else "")
