"""The words of an old Hangul file (.hwp, format 5: 2002 and later), without Hangul. It can be read here, not written.

A .hwp is a small file system (OLE) with the text in `BodyText/Section0`, `Section1`, ... Each is a row of records, packed with deflate:
paragraphs, and for a table its cells, which hold paragraphs of their own. From Hancom's public description of the format.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from types import SimpleNamespace as Bag

_PARA_HEADER, _PARA_TEXT, _CTRL_HEADER, _LIST_HEADER, _TABLE = 66, 67, 71, 72, 77
_SHORT = {0, 10, 13, *range(24, 32)}  # control characters of one letter; all others below 32 take eight
_MOST = 60_000_000  # bytes of one unpacked part


class _Record:
    __slots__ = ("tag", "level", "data", "inside")

    def __init__(self, tag: int, level: int, data: bytes) -> None:
        self.tag, self.level, self.data, self.inside = tag, level, data, []


def _records(data: bytes) -> list[_Record]:
    """The records as a tree: what belongs to one is `inside` it."""
    top, path, at = [], [], 0
    while at + 4 <= len(data):
        head = int.from_bytes(data[at:at + 4], "little")
        tag, level, size = head & 0x3FF, head >> 10 & 0x3FF, head >> 20
        at += 4
        if size == 0xFFF:
            size = int.from_bytes(data[at:at + 4], "little")
            at += 4
        one = _Record(tag, level, data[at:at + size])
        at += size
        while path and path[-1].level >= level:
            path.pop()
        (path[-1].inside if path else top).append(one)
        path.append(one)
    return top


def _words(data: bytes) -> str:
    out, at = [], 0
    codes = struct.unpack(f"<{len(data) // 2}H", data[: len(data) // 2 * 2])
    while at < len(codes):
        c = codes[at]
        if c >= 32:
            out.append(c)
            at += 1
            continue
        if c in (9, 10):  # a tab, a new line inside the paragraph
            out.append(c)
        elif c in (24, 30, 31):  # a hyphen, blanks that hold words together
            out.append(ord("-") if c == 24 else 32)
        at += 1 if c in _SHORT else 8
    return struct.pack(f"<{len(out)}H", *out).decode("utf-16-le", "replace")


def _paragraph(record: _Record):
    """(its words, the tables that stand in it, the words of the boxes, notes and headings in it)."""
    text, tables, beside = "", [], []
    for one in record.inside:
        if one.tag == _PARA_TEXT:
            text = _words(one.data)
        elif one.tag == _CTRL_HEADER:
            table = next((r for r in one.inside if r.tag == _TABLE), None)
            if table is not None and one.data[:4] == b" lbt":
                tables.append(_table(one))
                beside += _caption(one)
            else:
                beside += _loose(one)
    return text.strip("\n"), tables, beside


def _loose(record: _Record) -> list:
    """Paragraphs anywhere below: in a text box, a foot note, the head of the page."""
    found = []
    for one in record.inside:
        if one.tag == _PARA_HEADER:
            found += _blocks([one])
        else:
            found += _loose(one)
    return found


def _caption(control: _Record) -> list:
    """What is written over or under a table: it stands before the table itself."""
    found = []
    for one in control.inside:
        if one.tag == _TABLE:
            break
        found += _blocks([one]) if one.tag == _PARA_HEADER else _loose(one)
    return found


def _table(control: _Record):
    """The cells, in rows. A cell is a list header, followed by its paragraphs."""
    cells, now, past = [], None, False
    for one in control.inside:
        if one.tag == _TABLE:
            past = True  # what comes before it is the caption
        elif one.tag == _LIST_HEADER and past and len(one.data) >= 16:
            column, row = struct.unpack("<HH", one.data[8:12])
            now = (row, column, [])
            cells.append(now)
            now[2].extend(_cell_words(_loose(one)))
        elif one.tag == _PARA_HEADER and now is not None:
            now[2].extend(_cell_words(_blocks([one])))
    rows: dict[int, list] = {}
    for row, column, words in sorted(cells, key=lambda c: c[:2]):
        rows.setdefault(row, []).append(Bag(text="\n".join(words).strip()))
    return Bag(rows=[Bag(cells=row) for row in rows.values()])


def _cell_words(blocks: list) -> list[str]:
    return [b.text if hasattr(b, "text") else "\n".join(" | ".join(c.text for c in r.cells) for r in b.rows) for b in blocks]


def _blocks(records: list[_Record]) -> list:
    """Paragraphs (`text`) and tables (`rows`) in their order; a table comes after the paragraph it stands in."""
    out = []
    for one in records:
        if one.tag == _PARA_HEADER:
            text, tables, beside = _paragraph(one)
            out += [Bag(text=text, style=None), *tables, *beside]
    return out


def blocks(path: Path) -> list:
    """Everything written in the file. ValueError: it cannot be read, with the reason in words."""
    try:
        import olefile
    except ImportError:
        raise ValueError(".hwp files need olefile: pip install olefile") from None
    try:
        with path.open("rb") as f:
            is_ole = f.read(8) == olefile.MAGIC
        if not is_ole:
            raise ValueError(f"{path.name} is not a Hangul 5 file (damaged, or from before 2002)")
        with olefile.OleFileIO(str(path)) as ole:
            if not ole.exists("FileHeader"):
                raise ValueError(f"{path.name} is not a Hangul file")
            head = ole.openstream("FileHeader").read(64)
            if not head.startswith(b"HWP Document File") or len(head) < 40:
                raise ValueError(f"{path.name} is not a Hangul file")
            flags = int.from_bytes(head[36:40], "little")
            if flags & 2:
                raise ValueError(f"{path.name} is protected with a password: ask the user to open it in Hangul")
            if flags & 4:  # made for giving out: its text is locked, the first page is there in plain
                first = ole.openstream("PrvText").read().decode("utf-16-le", "replace") if ole.exists("PrvText") else ""
                if not first.strip():
                    raise ValueError(f"{path.name} is locked for giving out (배포용 문서): only Hangul shows it")
                return [Bag(text=line.rstrip("\r"), style=None) for line in [*first.split("\n"), "(only the beginning: the rest is locked for giving out, 배포용 문서)"]]
            names = sorted((int(n[1][7:]), n) for n in ole.listdir() if len(n) == 2 and n[0] == "BodyText" and n[1][7:].isdigit())
            out = []
            for _, name in names:
                data = ole.openstream(name).read()
                if flags & 1:
                    data = zlib.decompressobj(-15).decompress(data, _MOST)
                out += _blocks(_records(data))
            return out
    except ValueError:
        raise
    except PermissionError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged
        raise ValueError(f"{path.name} cannot be read (damaged?): {type(exc).__name__}") from None
