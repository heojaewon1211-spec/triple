"""PowerPoint files without clicking: read what is on the slides, change the words, add slides.

Only .pptx files inside the user's own folders. One card asks before a file is changed, and a copy of the
file as it was stays beside it. Places and sizes are percent of the slide, so they mean the same everywhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .files import keep_write, resolve
from .sheets import _copy_beside

MAX_CHANGES, MAX_READ = 200, 20000
_LAYOUTS = {"title": 0, "제목": 0, "content": 1, "내용": 1, "section": 2, "구역": 2, "two": 3, "둘": 3, "title only": 5,
            "제목만": 5, "blank": 6, "빈": 6}
_KINDS = {"text": ("slide", "shape"), "cell": ("slide", "shape", "text"), "replace": ("with",), "add": (), "notes": ("slide",),
          "textbox": ("slide", "x", "y", "w", "h"), "picture": ("slide", "x", "y"), "place": ("slide", "shape")}


def _pptx():
    try:
        import pptx
    except ImportError:
        raise ValueError('slides need python-pptx: pip install -e ".[windows]"') from None
    return pptx


def _slide_file(file: str, home: Path | None) -> Path:
    path = resolve(file, home)
    if path.suffix.lower() != ".pptx":
        raise ValueError(f"{path.name}: only .pptx files (save a .ppt or .pptm as .pptx first)")
    return path


def _all_shapes(shapes):
    for s in shapes:
        yield s
        if s.shape_type is not None and int(s.shape_type) == 6:  # a group
            yield from _all_shapes(s.shapes)


def _texts(shape):
    """Every text frame of a shape: its own, or one for each cell of a table."""
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                yield cell.text_frame
    elif shape.has_text_frame:
        yield shape.text_frame


def _percent(shape, deck) -> str:
    if shape.left is None or shape.width is None:
        return "where the layout puts it"
    w, h = deck.slide_width, deck.slide_height
    return (f"x {shape.left * 100 / w:.0f} y {shape.top * 100 / h:.0f} "
            f"w {shape.width * 100 / w:.0f} h {shape.height * 100 / h:.0f}")


def _numbers(slides: str, count: int) -> list[int]:
    if not str(slides).strip():
        return list(range(1, count + 1))
    out = []
    for part in str(slides).split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if m is None:
            raise ValueError(f'slides are like "3" or "2-5", not {slides!r}')
        out += range(int(m.group(1)), min(int(m.group(2) or m.group(1)), count) + 1)
    return [n for n in out if 1 <= n <= count]


def read(file: str, slides: str = "", home: Path | None = None) -> str:
    path = _slide_file(file, home)
    if not path.is_file():
        raise ValueError(f"no such file: {path}")
    deck = _open(path)
    count = len(deck.slides)
    out = [f"{path.name}: {count} slide(s), {deck.slide_width / 914400:.1f} x {deck.slide_height / 914400:.1f} in; "
           "places in % of the slide"]
    size = 0
    for n in _numbers(slides, count):
        slide = deck.slides[n - 1]
        rows = [f"slide {n} [{slide.slide_layout.name}]"]
        for s in _all_shapes(slide.shapes):
            if getattr(s, "has_table", False) and s.has_table:
                words = " | ".join(" / ".join(c.text for c in r.cells) for r in s.table.rows)
            else:
                words = s.text_frame.text if s.has_text_frame else ""
            words = words.replace("\n", " ⏎ ").replace("\v", " ")
            rows.append(f"  #{s.shape_id} {s.name} ({_percent(s, deck)})" + (f": {words}" if words else ""))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None \
                and slide.notes_slide.notes_text_frame.text.strip():
            rows.append("  notes: " + slide.notes_slide.notes_text_frame.text.replace("\n", " ⏎ "))
        text = "\n".join(rows)
        size += len(text)
        if size > MAX_READ:
            out.append(f'... more; go on with slides "{n}-{count}"')
            break
        out.append(text)
    return "\n".join(out)


def _open(path: Path):
    from .unpacked import check

    check(path)
    try:
        return _pptx().Presentation(str(path))
    except (ValueError, PermissionError):
        raise
    except Exception as exc:  # noqa: BLE001 - damaged, protected with a password, or not PowerPoint at all
        raise ValueError(f"{path.name} cannot be read (damaged, or protected with a password?): {type(exc).__name__}") from None


@dataclass
class Job:
    path: Path
    changes: list
    card: str
    home: Path | None = None


def _kind(change: dict) -> str:
    kinds = [k for k in ("replace", "add", "textbox", "picture", "cell", "text", "notes") if k in change]
    if "add" in kinds:
        return "add"
    if "cell" in kinds:
        return "cell"
    if len(kinds) == 1:
        return kinds[0]
    if not kinds and {"x", "y", "w", "h"} & set(change):
        return "place"
    raise ValueError(f"not one clear change: {change!r}")


def plan(file: str, changes: list, home: Path | None = None) -> Job:
    path = _slide_file(file, home)
    if not isinstance(changes, list) or not changes or not all(isinstance(c, dict) for c in changes):
        raise ValueError('changes must be a list: [{"add": "title", "title": "소개"}, {"slide": 2, "shape": 3, "text": "..."}]')
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"at most {MAX_CHANGES} changes at once")
    for c in changes:
        kind = _kind(c)
        lacks = [k for k in _KINDS[kind] if k not in c]
        if lacks:
            raise ValueError(f"{kind} needs {', '.join(lacks)}: {c!r}")
        for k in ("x", "y", "w", "h"):
            if k in c and (isinstance(c[k], bool) or not isinstance(c[k], (int, float)) or not -100 <= c[k] <= 200):
                raise ValueError(f"{k} is a percentage of the slide, not {c[k]!r}")
        if any(c.get(k, 1) <= 0 for k in ("w", "h")):
            raise ValueError("w and h are more than 0")
        if kind == "replace" and not str(c["replace"]):
            raise ValueError("replace what?")
    added = sum(1 for c in changes if "add" in c)
    said = ", ".join(t for t in (f"슬라이드 {added}장 추가" if added else "",
                                 f"{len(changes) - added}곳 수정" if len(changes) > added else "") if t)
    new = "" if path.exists() else " (새 파일)"
    if path.exists():
        _made(path, changes, home)  # what cannot be done is said now, before the user is asked
    return Job(path, changes, f"{path.name}{new}\n{said}: 저장할까요?", home)


def _new_deck():
    """A wide (16:9) deck; the template that comes with python-pptx is 4:3, so its boxes are stretched too."""
    deck = _pptx().Presentation()
    wide = 12192000
    ratio = wide / deck.slide_width
    deck.slide_width = wide
    for part in [deck.slide_master, *deck.slide_layouts]:
        for s in part.shapes:
            if s._element.xpath("./p:spPr/a:xfrm"):  # its own place, not one taken from the master
                s.left, s.width = round(s.left * ratio), round(s.width * ratio)
    return deck


def _shape_of(slide, which):
    shapes = list(_all_shapes(slide.shapes))
    if isinstance(which, int) or str(which).lstrip("#").isdigit():
        hits = [s for s in shapes if s.shape_id == int(str(which).lstrip("#"))]
    else:
        want = str(which).casefold()
        if want in ("title", "제목") and slide.shapes.title is not None:
            return slide.shapes.title
        hits = [s for s in shapes if s.name.casefold() == want]
    if len(hits) != 1:
        raise ValueError(f"no single shape {which!r} on that slide: use a number from read_slides (#3)")
    return hits[0]


def _set_text(frame, text: str) -> None:
    """New words that look like the old ones: each paragraph keeps the style of the one that was there."""
    import copy

    lines = str(text).replace("\r\n", "\n").split("\n")
    old = list(frame.paragraphs)
    for i, line in enumerate(lines):
        if i < len(old):
            p = old[i]
        else:
            element = copy.deepcopy(frame.paragraphs[-1]._p)
            frame.paragraphs[-1]._p.addnext(element)
            p = frame.paragraphs[-1]
        runs = p.runs
        for br in p._p.xpath("./a:br | ./a:fld"):
            p._p.remove(br)
        if runs:
            runs[0].text = line
            for r in runs[1:]:
                p._p.remove(r._r)
        else:
            p.add_run().text = line
    for p in old[len(lines):]:
        p._p.getparent().remove(p._p)


def _replace(frame, old: str, new: str) -> int:
    """Replace inside a paragraph even where PowerPoint cut the word into pieces; every piece keeps its style."""
    count = 0
    for p in frame.paragraphs:
        runs = p.runs
        start = 0
        while True:
            at = "".join(r.text for r in runs).find(old, start)
            if at < 0:
                break
            pos, end, put = 0, at + len(old), False
            for r in runs:
                text, a, b = r.text, at - pos, end - pos
                pos += len(text)
                if b <= 0 or a >= len(text):
                    continue
                r.text = text[:max(0, a)] + ("" if put else new) + text[min(len(text), b):]
                put = True
            count += 1
            start = at + len(new)
    return count


def _style(frame, change: dict) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    colour = str(change.get("color") or "").lstrip("#")
    if colour and not re.fullmatch(r"[0-9a-fA-F]{6}", colour):
        raise ValueError(f"a color is like 1F6FEB, not {change['color']!r}")
    for p in frame.paragraphs:
        for r in p.runs:
            if change.get("size"):
                r.font.size = Pt(float(change["size"]))
            if "bold" in change:
                r.font.bold = bool(change["bold"])
            if colour:
                r.font.color.rgb = RGBColor.from_string(colour.upper())


def _add(deck, change: dict):
    layouts = deck.slide_layouts
    want = str(change["add"] or "content").strip().casefold()
    layout = next((x for x in layouts if x.name.casefold() == want), None)
    if layout is None:
        n = _LAYOUTS.get(want)
        if n is None:
            raise ValueError(f"no layout {change['add']!r}: " + ", ".join(x.name for x in layouts))
        layout = layouts[min(n, len(layouts) - 1)]
    slide = deck.slides.add_slide(layout)
    if change.get("title"):
        if slide.shapes.title is None:
            raise ValueError(f"the layout {layout.name} has no title")
        slide.shapes.title.text_frame.text = str(change["title"])
    body = change.get("body", change.get("text"))
    if body:
        spots = [p for p in slide.placeholders if p.placeholder_format.idx != 0 and p.has_text_frame
                 and int(p.placeholder_format.type or 0) not in (13, 15, 16)]  # not the number, footer or date
        if not spots:
            raise ValueError(f"the layout {layout.name} has no place for text: use textbox")
        spots[0].text_frame.text = "\n".join(map(str, body)) if isinstance(body, list) else str(body)
    if change.get("notes"):
        slide.notes_slide.notes_text_frame.text = str(change["notes"])
    return slide


def _apply(deck, change: dict, home: Path | None) -> int:
    kind = _kind(change)
    if kind == "add":
        _add(deck, change)
        return 1
    if change.get("slide") is not None:
        n = int(change["slide"])
        if not 1 <= n <= len(deck.slides):
            raise ValueError(f"there is no slide {n} (1 to {len(deck.slides)})")
        slides = [deck.slides[n - 1]]
    else:
        slides = list(deck.slides)
    if kind == "replace":
        done = sum(_replace(f, str(change["replace"]), str(change["with"]))
                   for s in slides for shape in _all_shapes(s.shapes) for f in _texts(shape))
        if not done:
            raise ValueError(f"{change['replace']!r} is on none of these slides")
        return done
    slide, (w, h) = slides[0], (deck.slide_width, deck.slide_height)

    def at(key, whole):
        return round(change[key] * whole / 100) if key in change else None

    if kind == "notes":
        slide.notes_slide.notes_text_frame.text = str(change["notes"] or "")
    elif kind == "textbox":
        box = slide.shapes.add_textbox(at("x", w), at("y", h), at("w", w), at("h", h))
        box.text_frame.word_wrap = True
        box.text_frame.text = str(change["textbox"])
        _style(box.text_frame, change)
    elif kind == "picture":
        picture = resolve(change["picture"], home)
        if not picture.is_file():
            raise ValueError(f"no such picture: {picture}")
        try:
            slide.shapes.add_picture(str(picture), at("x", w), at("y", h), at("w", w), at("h", h))
        except Exception as exc:  # noqa: BLE001 - not a picture PowerPoint takes
            raise ValueError(f"{picture.name} is not a picture that fits in a slide: {type(exc).__name__}") from None
    else:
        shape = _shape_of(slide, change["shape"])
        if kind == "cell":
            if not getattr(shape, "has_table", False) or not shape.has_table:
                raise ValueError(f"{shape.name} is not a table")
            row, column = change["cell"]
            if not (1 <= row <= len(shape.table.rows) and 1 <= column <= len(shape.table.columns)):
                raise ValueError(f"the table has {len(shape.table.rows)} x {len(shape.table.columns)} cells")
            _set_text(shape.table.cell(row - 1, column - 1).text_frame, change["text"])
        elif kind == "text":
            if not shape.has_text_frame:
                raise ValueError(f"{shape.name} holds no text")
            _set_text(shape.text_frame, change["text"])
            _style(shape.text_frame, change)
        if {"x", "y", "w", "h"} & set(change):
            place = [shape.left, shape.top, shape.width, shape.height]  # all four, or the layout's are lost
            for i, (key, whole) in enumerate((("x", w), ("y", h), ("w", w), ("h", h))):
                place[i] = at(key, whole) if key in change else place[i]
            shape.left, shape.top, shape.width, shape.height = place
    return 1


def _made(path: Path, changes: list, home: Path | None):
    """(the slides with the changes in them, how many there were); nothing is saved."""
    deck, done = _open(path) if path.exists() else _new_deck(), 0
    for i, change in enumerate(changes, 1):
        try:
            done += _apply(deck, change, home)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"change {i}: {exc}; nothing was saved") from None
    return deck, done


def write(job: Job) -> str:
    path = job.path
    if path.with_name("~$" + path.name).exists():
        raise ValueError(f"{path.name} is open in PowerPoint: ask the user to save and close it there, then call this again")
    there = path.exists()
    deck, done = _made(path, job.changes, job.home)
    copy = _copy_beside(path) if there else None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{path.stem}.triple{path.suffix}")
    try:
        deck.save(str(tmp))
        tmp.replace(path)  # whole or not at all
    except PermissionError:
        raise ValueError(f"{path.name} is in use by another program; nothing was changed") from None
    finally:
        tmp.unlink(missing_ok=True)
    keep_write(path, copy)
    return (f"{done} change(s) in {path.name}, now {len(deck.slides)} slide(s)"
            + (f"; the file as it was: {copy.name}" if copy else "")
            + "; open it and look at it: words can run over their box")
