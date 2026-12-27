"""The whole text of a page or a document in one go, also what is further down: no scrolling, no pictures (2.8.0).

What Windows tells about a window comes as pieces with their places. Here they become lines again, whatever program they are of: what stands side
by side with a gap between is a row of a table, what follows close is the same sentence.
"""

from __future__ import annotations

import re

MAX_READ = 16000
AHEAD = 9000  # what goes along with a request, unasked
_HOLDS = {"ListItem", "DataItem", "TreeItem", "HeaderItem", "Header", "Hyperlink"}  # their name says what stands in them
_CELLS = {"DataItem", "HeaderItem", "Header"}
_A_CLASS = re.compile(r"[A-Za-z_]\w*(?:\.\w+){1,}")  # "App.Models.Row": a program that gave its rows no name


def _once(found: list) -> list:
    """A cell and the words in it say the same: the words when they are all there, else the cell."""
    out, drop, cells = [], set(), set()
    for i, (name, kind, (left, top, right, bottom)) in enumerate(found):
        text = _bare(name)
        if i in drop or not text or right - left < 3 or bottom - top < 3 or kind in _HOLDS and _A_CLASS.fullmatch(name.strip()):
            continue
        if kind in _HOLDS:
            parts, size = [], 0
            for j in range(i + 1, len(found)):
                one, _, (x0, y0, x1, y1) = found[j]
                if not (left - 2 <= x0 and x1 <= right + 2 and top - 2 <= y0 and y1 <= bottom + 2):
                    break
                if _bare(one) and _bare(one) in text:
                    parts.append(j)
                    size += len(_bare(one))
            if size >= 0.6 * len(text):
                if kind in _CELLS:
                    cells.add(parts[0])
                continue
            drop.update(parts)
        out.append((name, "cell" if kind in _CELLS or i in cells else kind, found[i][2]))
    return out


def lines_of(found: list) -> list[str]:
    """`found`: (name, kind, (left, top, right, bottom)) in the order of the window."""
    out: list[str] = []
    line, last, ends = "", None, False
    for name, kind, (left, top, right, bottom) in _once(found):
        text = " ".join(name.split())
        gap = None
        if last is not None:
            low = min(bottom - top, last[3] - last[1])
            if min(bottom, last[3]) - max(top, last[1]) >= 0.5 * low:  # on the same height
                if left >= last[2] - 2 and kind == "cell":
                    gap = " | "
                elif left >= last[2] - 2:
                    gap = " | " if left - last[2] > max(10, 0.8 * low) else " " if left - last[2] > 0.15 * low or name[:1].isspace() or ends else ""
                elif top >= last[1] - 2:  # goes on in the last line of what came before
                    gap = " " if name[:1].isspace() or ends else ""
        ends = name[-1:].isspace()
        if gap is None:
            if line:
                out.append(line)
            line = text
        else:
            line += gap + text
        last = (left, top, right, bottom)
    if line:
        out.append(line)
    return [t for i, t in enumerate(out) if i == 0 or t != out[i - 1]]


def of_a_text(text: str) -> list[str]:
    return [line for line in (" ".join(t.split()) for t in re.split(r"[\r\n\v\f]+", text.replace("\a", " | "))) if line]


def _bare(s: str) -> str:
    return re.sub(r"\s+", "", s).casefold()


def part(lines: list[str], start: int = 1, about: str = "", limit: int = MAX_READ) -> str:
    """The lines from `start`, or only those around the words of `about`."""
    count = len(lines)
    want = [_bare(w) for w in about.split()]
    if want:
        near = [_bare(" ".join(lines[max(0, i - 1): i + 2])) for i in range(count)]
        hits = [i for i in range(count) if _bare(about) in _bare(lines[i])] \
            or [i for i in range(count) if all(w in _bare(lines[i]) for w in want)] \
            or [i for i in range(count) if any(w in _bare(lines[i]) for w in want) and all(w in near[i] for w in want)] \
            or [i for i in range(count) if any(w in _bare(lines[i]) for w in want)]
        if not hits:
            return f"{count} lines, none with {about!r}. Without about you get all of them."
        chosen = sorted({j for i in hits[:40] for j in range(max(0, i - 2), min(count, i + 3))})
    else:
        chosen = list(range(max(0, start - 1), count))
        if not chosen:
            return f"It has only {count} lines."
    out, size, before = [], 0, None
    for i in chosen:
        text = lines[i][:limit]
        if size and size + len(text) > limit:
            out.append(f"... more: go on with start={i + 1} (of {count} lines)" if not want else "... more: ask with other words")
            break
        if want and i - 1 != before:
            out.append(f"[line {i + 1}]")
        out.append(text)
        size, before = size + len(text) + 1, i
    return "\n".join(out)
