"""Hangul (한글) files, .hwpx: the same as triple.documents does for Word, without Hangul itself.

A .hwpx is a zip of XML (KS X 6101, OWPML). Only the paragraphs that change are written anew; everything else in the
file stays as it is, byte for byte. Hangul keeps where each line begins (`linesegarray`) and trusts it, so that is taken
out of what changed: Hangul works it out again when it opens the file. The old .hwp is another format and is left alone.
"""

from __future__ import annotations

import copy
import re
import zipfile
from pathlib import Path

P = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
H = "{http://www.hancom.co.kr/hwpml/2011/head}"
MOST_BYTES = 200_000_000
_STYLES = {"제목": "개요 1", "큰제목": "개요 1", "title": "개요 1", "본문": "바탕글", "normal": "바탕글",
           **{k: f"개요 {n}" for n in (1, 2, 3) for k in (f"제목{n}", f"h{n}")}}


def _parse(data: bytes):
    try:
        from lxml import etree
    except ImportError:
        raise ValueError('Hangul files need lxml: pip install -e ".[windows]"') from None

    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))


class Hangul:
    def __init__(self, path: Path) -> None:
        try:
            with zipfile.ZipFile(path) as z:
                self.infos = z.infolist()
                if sum(i.file_size for i in self.infos) > MOST_BYTES:
                    raise ValueError(f"{path.name} is too large")
                self.files = {i.filename: z.read(i) for i in self.infos}
            if b"encryption-data" in self.files.get("META-INF/manifest.xml", b""):
                raise ValueError(f"{path.name} is protected with a password")
            names = sorted((n for n in self.files if re.fullmatch(r"Contents/section\d+\.xml", n)),
                           key=lambda n: int(re.sub(r"\D", "", n)))
            if not names:
                raise ValueError(f"{path.name} is no Hangul document (.hwpx)")
            self.roots = {n: _parse(self.files[n]) for n in names}
        except (ValueError, OSError):
            raise
        except Exception as exc:  # noqa: BLE001 - damaged, or not a .hwpx at all
            raise ValueError(f"{path.name} cannot be read (damaged, or protected with a password?): {type(exc).__name__}") from None
        self.signed = any(n.startswith("META-INF/") and "signature" in n.lower() for n in self.files)
        self.paragraphs = [p for root in self.roots.values() for p in root.findall(P + "p")]
        self.tables = [t for p in self.paragraphs for t in _tables(p)]
        self._styles = None
        self.last: dict = {}

    # reading -----------------------------------------------------------------------------------------------------
    def styles(self) -> dict[str, dict]:
        if self._styles is None:
            head = self.files.get("Contents/header.xml")
            self._styles = {} if head is None else {
                s.get("name"): dict(s.attrib) for s in _parse(head).iter(H + "style") if s.get("type") == "PARA"}
        return self._styles

    def style_of(self, p) -> str:
        return next((n for n, s in self.styles().items() if s.get("id") == p.get("styleIDRef")), "")

    def save(self, path: Path) -> None:
        from lxml import etree

        for name, root in self.roots.items():
            new = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            if new != etree.tostring(_parse(self.files[name]), xml_declaration=True, encoding="UTF-8", standalone=True):
                self.files[name] = new
        if "Preview/PrvText.txt" in self.files:  # what the Explorer and mail programs show without opening it
            words = "\r\n".join(text(p) for root in self.roots.values() for p in root.iter(P + "p"))
            self.files["Preview/PrvText.txt"] = words[:1000].encode("utf-8")
        with zipfile.ZipFile(path, "w") as z:
            for i in self.infos:  # in the same order: "mimetype" is first and not packed
                z.writestr(i, self.files[i.filename], compress_type=i.compress_type)

    # changing ----------------------------------------------------------------------------------------------------
    def apply(self, change: dict, kind: str) -> int:
        return getattr(self, "_" + kind)(change)

    def _replace(self, change: dict) -> int:
        old, found = str(change["replace"]), 0
        for root in self.roots.values():
            for p in root.iter(P + "p"):
                n = _replace(p, old, str(change["with"]))
                if n:
                    _lay_out_again(p)
                found += n
        if not found:
            raise ValueError(f"{old!r} is nowhere in this file")
        return found

    def _text(self, change: dict) -> int:
        p = _one(self.paragraphs, change["paragraph"], "paragraph")
        _set_text(p, str(change["text"]))
        self._look(p, change.get("style"))
        return 1

    def _delete(self, change: dict) -> int:
        p = _one(self.paragraphs, change["delete"], "paragraph")
        if p.getparent() is None:
            raise ValueError(f"paragraph {change['delete']} is deleted twice")
        if any(True for _ in p.iter(P + "secPr", P + "tbl", P + "pic", P + "container")):
            raise ValueError(f"paragraph {change['delete']} holds the page layout, a table or a picture: it stays")
        p.getparent().remove(p)
        return 1

    def _cell(self, change: dict) -> int:
        table, (row, column) = _one(self.tables, change["table"], "table"), change["cell"]
        _fill(_one(_one(table.findall(P + "tr"), row, "row").findall(P + "tc"), column, "column"), change["text"])
        return 1

    def _row(self, change: dict) -> int:
        table = _one(self.tables, change["table"], "table")
        rows = table.findall(P + "tr")
        cells = rows[-1].findall(P + "tc") if rows else []
        spans = [c.find(P + "cellSpan") for c in cells]
        if not cells or any(s is not None and s.get("rowSpan", "1") != "1" for s in spans) \
                or sum(int(s.get("colSpan", "1")) if s is not None else 1 for s in spans) != int(table.get("colCnt", len(cells))):
            raise ValueError("the last row of that table is joined with others: add the row in Hangul")
        if len(change["row"]) > len(cells):
            raise ValueError(f"the table has {len(cells)} column(s)")
        new = copy.deepcopy(rows[-1])  # looks like the last one
        rows[-1].addnext(new)
        high = 0
        for i, cell in enumerate(new.findall(P + "tc")):
            for run in cell.iter(P + "run"):
                for e in [e for e in run if e.tag != P + "t"]:
                    run.remove(e)  # a picture or a field of the row above is not this row's
            _fill(cell, change["row"][i] if i < len(change["row"]) else "")
            at, size = cell.find(P + "cellAddr"), cell.find(P + "cellSz")
            if at is not None:
                at.set("rowAddr", str(len(rows)))
            high = max(high, int(size.get("height", "0")) if size is not None else 0)
        table.set("rowCnt", str(len(rows) + 1))
        size = table.find(P + "sz")
        if size is not None:
            size.set("height", str(int(size.get("height", "0")) + high))
        return 1

    def _add(self, change: dict) -> int:
        after = change.get("after")
        before = _one(self.paragraphs, after, "paragraph") if after is not None else \
            list(self.roots.values())[-1].findall(P + "p")[-1]
        if before.getparent() is None:
            raise ValueError(f"paragraph {after} was deleted")
        # it looks like the one before it; a heading is followed by plain text
        run = next((r for r in before.findall(P + "run") if r.find(P + "t") is not None), before.find(P + "run"))
        new = before.makeelement(P + "p", {k: before.get(k, "0") for k in ("paraPrIDRef", "styleIDRef")}
                                 | {"id": "0", "pageBreak": "0", "columnBreak": "0", "merged": "0"})
        made = new.makeelement(P + "run", {"charPrIDRef": run.get("charPrIDRef", "0") if run is not None else "0"})
        made.append(made.makeelement(P + "t", {}))
        new.append(made)
        _set_text(new, str(change["add"]))
        self._look(new, change.get("style") or ("본문" if self.style_of(before).startswith("개요") else None))
        self.last.get(after, before).addnext(new)
        if after is not None:
            self.last[after] = new  # the next one after the same paragraph comes below this one
        return 1

    def _new_table(self, change: dict) -> int:
        raise ValueError("a new table in a Hangul file is not possible yet: fill or lengthen one that is there")

    def _look(self, p, name) -> None:
        if not name:
            return
        style = self.styles().get(_STYLES.get(str(name).replace(" ", "").casefold(), str(name)))
        if style is None:
            raise ValueError(f"no style {name!r} in this file: {', '.join(list(self.styles())[:30])}")
        p.set("styleIDRef", style["id"])
        p.set("paraPrIDRef", style.get("paraPrIDRef", "0"))
        for run in p.findall(P + "run"):
            run.set("charPrIDRef", style.get("charPrIDRef", "0"))


# what a paragraph says ---------------------------------------------------------------------------------------------
_SIGNS = {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
_MARKS = {"markpenBegin", "markpenEnd", "titleMark"}  # they take no room between the letters


def _pieces(p) -> list[tuple[object, str, str]]:
    """(element, "text" or "tail", the words); an element of None: something else stands there."""
    out: list = []
    for run in p.findall(P + "run"):
        for t in run:
            if t.tag != P + "t":
                if t.tag != P + "secPr":
                    out.append((None, "", ""))
                continue
            out.append((t, "text", t.text or ""))
            for e in t:
                name = e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""
                if name not in _MARKS:
                    out.append((None, "", _SIGNS.get(name, "")))
                out.append((e, "tail", e.tail or ""))
    return out


def text(p) -> str:
    return "".join(words for _, _, words in _pieces(p))


def _tables(p) -> list:
    return [t for run in p.findall(P + "run") for t in run.findall(P + "tbl")]


def cell_text(cell) -> str:
    return " / ".join(text(p) for p in cell.iterfind(f"{P}subList/{P}p"))


def _one(items: list, n, what: str):
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(items):
        raise ValueError(f"there is no {what} {n!r} (1 to {len(items)})")
    return items[n - 1]


def _lay_out_again(p) -> None:
    """Forget where the lines of this paragraph began, and of those that hold it (a table grows with its cell)."""
    for e in [p, *p.iterancestors(P + "p")]:
        for kept in e.findall(P + "linesegarray"):
            e.remove(kept)


def _replace(p, old: str, new: str) -> int:
    """Also where Hangul cut the words into pieces; every piece keeps its look."""
    count = start = 0
    while True:
        parts = [(e, where, "\0" if e is None else words) for e, where, words in _pieces(p)]
        at = "".join(w for _, _, w in parts).find(old, start)
        if at < 0:
            return count
        pos, end, put = 0, at + len(old), False
        for e, where, words in parts:
            a, b = at - pos, end - pos
            pos += len(words)
            if b <= 0 or a >= len(words) or e is None:
                continue
            setattr(e, where, words[:max(0, a)] + ("" if put else new) + words[min(len(words), b):])
            put = True
        count, start = count + 1, at + len(new)


def _set_text(p, words: str) -> None:
    """New words with the look of the first words that were there."""
    runs = p.findall(P + "run")
    if any(True for run in runs for _ in run.iterfind(f"{P}ctrl/{P}fieldBegin")):
        raise ValueError("there is a link or a field in that paragraph: use replace, or it would be lost")
    ts = [t for run in runs for t in run.findall(P + "t")]
    if not ts:
        run = p.makeelement(P + "run", {"charPrIDRef": runs[-1].get("charPrIDRef", "0") if runs else "0"})
        ts = [run.makeelement(P + "t", {})]
        run.append(ts[0])
        if runs:
            runs[-1].addnext(run)
        else:
            p.insert(0, run)
    first, *others = ts
    for e in list(first):
        first.remove(e)
    lines = words.replace("\r\n", "\n").split("\n")
    first.text = lines[0]
    for line in lines[1:]:
        cut = first.makeelement(P + "lineBreak", {})
        cut.tail = line
        first.append(cut)
    for t in others:
        t.getparent().remove(t)
    _lay_out_again(p)


def _fill(cell, words) -> None:
    ps = cell.findall(f"{P}subList/{P}p")
    if not ps:
        raise ValueError("that cell cannot be written")
    if any(True for p in ps for _ in p.iter(P + "tbl", P + "pic")):
        raise ValueError("there is a table or a picture in that cell: use replace, or it would be lost")
    _set_text(ps[0], str(words))
    for p in ps[1:]:
        p.getparent().remove(p)
