"""Spreadsheets without clicking: reading and writing cells of .xlsx and .csv files in one step (old .xls files are only read).

A file open in Excel is written through Excel itself (the user sees it at once and saves it themselves).
Otherwise the file is written directly and a copy of how it was stays beside it. A file with things that
direct writing would lose (charts, pictures, macros) is left alone: open it in Excel first.
"""

from __future__ import annotations

import csv
import datetime
import io
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .unpacked import check
from .files import keep_write, resolve

MAX_CELLS, MAX_READ = 200_000, 5000
_START = re.compile(r"^[A-Za-z]{1,3}[1-9]\d{0,6}$")


@dataclass
class Job:
    path: Path
    start: str
    rows: list
    sheet: str
    cells: int
    card: str


def _openpyxl():
    try:
        import openpyxl
    except ImportError:
        raise ValueError('spreadsheets need the windows extra: pip install -e ".[windows]"') from None
    return openpyxl


_PLAIN = (".csv", ".tsv")


def _sheet_file(file: str, home: Path | None, write: bool = False) -> Path:
    path = resolve(file, home)
    kind = path.suffix.lower()
    if write and kind == ".xls":
        raise ValueError(f"{path.name}: an old .xls file can be read here, not written (save it as .xlsx first)")
    if kind not in (".xlsx", ".xlsm", ".xls", *_PLAIN):
        raise ValueError(f"{path.name}: only .xlsx, .xlsm, .xls, .csv and .tsv files")
    return path


def _letters(column: int) -> str:
    out = ""
    while column > 0:
        column, rest = divmod(column - 1, 26)
        out = chr(65 + rest) + out
    return out


def _corners(cells: str) -> tuple[int | None, ...]:
    """(first column, first row, last column, last row) of "A1:C9", "B:C" or "D4"; a CSV needs no Excel for it."""
    m = re.fullmatch(r"([A-Z]{1,3})?(\d+)?(?::([A-Z]{1,3})?(\d+)?)?", cells.replace("$", "").strip().upper())
    if m is None or not any(m.groups()):
        raise ValueError(f"not a range of cells: {cells}")

    def number(letters):
        n = 0
        for ch in letters or "":
            n = n * 26 + ord(ch) - 64
        return n or None

    a, b, c, d = m.groups()
    if ":" not in cells:
        c, d = a, b
    return number(a), int(b) if b else None, number(c), int(d) if d else None


def _csv_kind(path: Path) -> tuple[str, str, str]:
    """(text, encoding, what stands between the columns): Korean Excel saves cp949, some programs ; or tabs."""
    raw = path.read_bytes()
    known = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    for enc in (known, "cp949"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        return text, enc, _between(text)
    raise ValueError(f"{path.name}: unknown text encoding")


def _between(text: str) -> str:
    """A comma, unless the first rows are a table only with ; or tabs (a title line alone says nothing)."""
    def same(c: str) -> int:  # how many rows have the usual number of columns
        rows = [len(r) for r, _ in zip(csv.reader(io.StringIO(text, newline=""), delimiter=c), range(30)) if any(r)]
        many = [n for n in rows if n > 1]
        most = max((many.count(n) for n in many), default=0)
        return most if most * 2 > len(rows) else 0

    return max(",;\t", key=lambda c: (same(c), c == ","))  # "이바다;3,400": more rows are alike with ; than with the commas in the numbers


def _read_csv(path: Path) -> list[list[str]]:
    text, _, between = _csv_kind(path)
    return [list(r) for r in csv.reader(io.StringIO(text, newline=""), delimiter=between)]


def _read_xls(path: Path, sheet: str) -> tuple[str, list[list[str]]]:
    """An .xls: Excel before 2007, or what banks and offices give out under that name, a web page with a table in it."""
    with path.open("rb") as f:
        begins = f.read(2000)
    if begins[:4] == b"PK\x03\x04":
        raise ValueError(f"{path.name} is a new Excel file with an old name: rename it to .xlsx")
    if begins[:4] != b"\xd0\xcf\x11\xe0":
        if re.search(rb"<(?:html|table|meta|!doctype)", begins, re.I):
            return path.name + " (a web page's table)", _tables_of_a_page(path)
        if b"\0" in begins and begins[:2] not in (b"\xff\xfe", b"\xfe\xff") or not begins.strip():
            raise ValueError(f"{path.name} is not an Excel file (damaged?)")
        return path.name, _read_csv(path)
    try:
        import xlrd
    except ImportError:
        raise ValueError(f"{path.name}: old .xls files need xlrd: pip install xlrd (or save it as .xlsx)") from None
    try:
        book = xlrd.open_workbook(str(path), on_demand=True, logfile=io.StringIO())
    except PermissionError:
        raise
    except Exception as exc:  # noqa: BLE001 - damaged, or it has a password
        raise ValueError(f"{path.name} cannot be read (damaged, or protected with a password?): {exc}") from None
    names = book.sheet_names()
    if sheet and sheet not in names:
        raise ValueError(f"no sheet {sheet!r}; there are {', '.join(names)}")
    ws = book.sheet_by_name(sheet) if sheet else book.sheet_by_index(0)

    def words(cell) -> str:
        if cell.ctype == 2:  # a number
            return str(int(cell.value)) if cell.value == int(cell.value) else repr(cell.value)
        if cell.ctype == 3:
            try:
                return str(xlrd.xldate_as_datetime(cell.value, book.datemode)).removesuffix(" 00:00:00")
            except (ValueError, OverflowError):
                return str(cell.value)
        return str(bool(cell.value)) if cell.ctype == 4 else xlrd.error_text_from_code.get(cell.value, "") if cell.ctype == 5 else str(cell.value)

    return f"{path.name} [{ws.name}] (sheets: {', '.join(names)})", [[words(c) for c in ws.row(y)] for y in range(ws.nrows)]


def _tables_of_a_page(path: Path) -> list[list[str]]:
    from html.parser import HTMLParser

    raw = path.read_bytes()
    said = re.search(rb"charset=[\"']?([\w-]+)", raw[:4000])
    for enc in dict.fromkeys(((said[1].decode("ascii") if said else "utf-8"), "utf-8", "cp949")):
        try:
            text = raw.decode(enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        text = raw.decode("cp949", "replace")

    class Rows(HTMLParser):
        rows: list[list[str]] = []
        inside, quiet = False, 0

        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self.rows.append([])
            elif tag in ("td", "th") and self.rows:
                self.rows[-1].append("")
                self.inside = True
            elif tag == "br" and self.inside:
                self.rows[-1][-1] += " "
            elif tag in ("style", "script"):
                self.quiet += 1

        def handle_endtag(self, tag):
            if tag in ("td", "th", "tr"):
                self.inside = False
            elif tag in ("style", "script"):
                self.quiet = max(0, self.quiet - 1)

        def handle_data(self, data):
            if self.inside and not self.quiet:
                self.rows[-1][-1] += data

    page = Rows()
    page.rows = []
    page.feed(text)
    rows = [[" ".join(c.split()) for c in r] for r in page.rows]
    if not any(map(any, rows)):
        raise ValueError(f"{path.name} is a web page without a table")
    return rows


def _not_worked_out(path: Path, part: str) -> set[str]:
    """The cells of one sheet that hold a formula without a value: written by something other than Excel.
    (Excel marks even an empty text result, so that is not one of them.)"""
    from xml.etree.ElementTree import iterparse

    found = set()
    with zipfile.ZipFile(path) as z:
        if b"f>" not in z.read(part.lstrip("/")):
            return found
        with z.open(part.lstrip("/")) as f:
            for _, e in iterparse(f):
                kind = e.tag.rsplit("}", 1)[-1]
                if kind == "c":
                    inside = {x.tag.rsplit("}", 1)[-1]: x.text for x in e}
                    if "f" in inside and not inside.get("v") and e.get("t") != "str":
                        found.add(e.get("r", ""))
                elif kind == "row":
                    e.clear()
    return found


def _as_seen(cell):
    """A number as its cell shows it where that is another one to a reader: 010-1234-5678 is kept as 1012345678."""
    v, how = cell.value, str(getattr(cell, "number_format", "") or "").replace('"', "").replace("\\", "")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if not isinstance(v, int) or isinstance(v, bool) or v < 0 or how.count("0") < 2 or not re.fullmatch(r"[0() -]+", how):
        return v
    left, out = list(str(v).zfill(how.count("0"))), []
    for c in reversed(how):
        out.append(left.pop() if c == "0" else c)
    return "".join(left) + "".join(reversed(out))


def _rows(ws, cells: str, most: int = MAX_READ, as_seen: bool = False) -> list[tuple]:
    from openpyxl.utils import range_boundaries

    box = dict(zip(("min_col", "min_row", "max_col", "max_row"), range_boundaries(cells))) if cells else {}
    ws.reset_dimensions()  # some programs write a wrong size into the file; count for ourselves
    rows, seen = [], 0
    for r in ws.iter_rows(values_only=not as_seen, **box):
        rows.append(tuple(map(_as_seen, r)) if as_seen else r)
        seen += max(1, len(r))
        if seen > most:
            break
    return rows


def _grid(path: Path, cells: str = "", sheet: str = "", most: int = MAX_READ, as_seen: bool = False) -> tuple[str, list[list[str]]]:
    """(the file and its sheets in words, every row as text)."""
    if not path.is_file():
        raise ValueError(f"no such file: {path}")
    if path.suffix.lower() in (*_PLAIN, ".xls"):
        head, rows = (path.name, _read_csv(path)) if path.suffix.lower() in _PLAIN else _read_xls(path, sheet)
        if cells:
            x0, y0, x1, y1 = _corners(cells)
            rows = [r[(x0 or 1) - 1:x1] for r in rows[(y0 or 1) - 1:y1]]
    else:
        check(path)
        try:
            book = _openpyxl().load_workbook(path, read_only=True, data_only=True)
        except (zipfile.BadZipFile, KeyError) as exc:
            raise ValueError(f"{path.name} cannot be read: {exc}") from None
        try:
            if sheet and sheet not in book.sheetnames:
                raise ValueError(f"no sheet {sheet!r}; there are {', '.join(book.sheetnames)}")
            ws = book[sheet] if sheet else book.worksheets[0]
            head = f"{path.name} [{ws.title}] (sheets: {', '.join(book.sheetnames)})"
            rows = [["" if v is None else str(v).removesuffix(" 00:00:00") if isinstance(v, datetime.datetime) else str(v) for v in r] for r in _rows(ws, cells, most, as_seen)]
            title = ws.title
            waiting = _not_worked_out(path, ws._worksheet_path) if any("" in r for r in rows) else set()
        finally:
            book.close()
        if waiting:
            from openpyxl.utils import get_column_letter, range_boundaries

            left, top = (n or 1 for n in (range_boundaries(cells)[:2] if cells else (1, 1)))  # "A:C" has no first row
            book = _openpyxl().load_workbook(path, read_only=True)
            try:
                for y, (r, raw) in enumerate(zip(rows, _rows(book[title], cells, most)), top):
                    for i, v in enumerate(raw):
                        if i < len(r) and r[i] == "" and v is not None and f"{get_column_letter(left + i)}{y}" in waiting:
                            r[i] = f"{getattr(v, 'text', v)} (not worked out until Excel opens it)"
            finally:
                book.close()
    return head, rows


def table(path: Path, sheet: str = "") -> list[list[str]]:
    """Every row of one sheet, as somebody sees it who opens the file. ValueError when there is too much of it."""
    rows = _grid(path, "", sheet, MAX_CELLS, True)[1]
    if sum(max(1, len(r)) for r in rows) > MAX_CELLS:
        raise ValueError(f"{path.name} has too many cells")
    return rows


def read(file: str, cells: str = "", sheet: str = "", home: Path | None = None) -> str:
    head, rows = _grid(_sheet_file(file, home), cells, sheet)
    out, seen = [], 0
    for r in rows:
        seen += max(1, len(r))
        if seen > MAX_READ:
            left, top = (n or 1 for n in (_corners(cells)[:2] if cells else (1, 1)))
            last = _letters(left + max(1, max(map(len, rows))) - 1)
            out.append(f"... more; go on with cells {_letters(left)}{top + len(out)}:{last}{top + 2 * len(out) - 1}")
            break
        out.append("\t".join(v.replace("\t", " ").replace("\n", " ") for v in r))
    return head + "\n" + "\n".join(out)


def _would_lose(path: Path) -> str:
    """What writing the file directly would throw away."""
    check(path)
    try:
        names = zipfile.ZipFile(path).namelist()
    except zipfile.BadZipFile:
        raise ValueError(f"{path.name} is not an Excel file, or it has a password") from None
    for part, what in (("xl/charts/", "charts"), ("xl/media/", "pictures"), ("xl/vbaProject", "macros"),
                       ("xl/pivotTables/", "pivot tables"), ("xl/drawings/drawing", "drawings"),
                       ("xl/slicers/", "slicers"), ("xl/activeX/", "controls")):
        if any(n.startswith(part) for n in names):
            return what
    if path.suffix.lower() == ".xlsm":
        return "the macro format"
    with zipfile.ZipFile(path) as z:
        if any(n.startswith("xl/worksheets/") and b"<extLst" in z.read(n) for n in names):
            return "newer drop-downs, formats or sparklines"
    return ""


def plan(file: str, start: str, rows: list, sheet: str = "", home: Path | None = None) -> Job:
    path = _sheet_file(file, home, write=True)
    if not _START.match(str(start)):
        raise ValueError(f"start must be a cell like B2, not {start!r}")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) for r in rows):
        raise ValueError('rows must be a list of rows: [["이름", "금액"], ["김", 3000]]')
    for r in rows:
        for v in r:
            if v is not None and not isinstance(v, (str, int, float, bool)):
                raise ValueError(f"a cell holds text or a number, not {v!r}")
    cells = sum(len(r) for r in rows)
    if not 0 < cells <= MAX_CELLS:
        raise ValueError(f"from 1 to {MAX_CELLS} cells at once")
    where = f"{path.name}" + ("" if path.suffix.lower() in _PLAIN else f" [{sheet or '첫 번째 시트'}]")
    new = "" if path.exists() else " (새 파일)"
    return Job(path, start.upper(), rows, sheet, cells, f"{where}{new}\n{start.upper()}부터 {cells}칸을 쓸까요?")


def _open_in_excel(path: Path):
    """The workbook, when the user has it open in Excel right now."""
    if sys.platform != "win32":
        return None
    try:
        import comtypes.client

        comtypes.CoInitialize()
        excel = comtypes.client.GetActiveObject("Excel.Application", dynamic=True)
        for i in range(1, excel.Workbooks.Count + 1):
            book = excel.Workbooks.Item(i)
            if str(book.FullName).casefold() == str(path).casefold():
                return book
    except Exception:  # noqa: BLE001 - no Excel, or it is busy with a dialog
        return None
    return None


def _write_in_excel(book, job: Job) -> str:
    try:
        ws = book.Worksheets.Item(job.sheet) if job.sheet else book.Worksheets.Item(1)
        copy = _free_name(job.path)
        book.SaveCopyAs(str(copy))
        width = max(len(r) for r in job.rows)
        first = ws.Range(job.start)
        row, column = first.Row, first.Column
        if all(len(r) == width for r in job.rows):
            target = ws.Range(ws.Cells.Item(row, column), ws.Cells.Item(row + len(job.rows) - 1, column + width - 1))
            target.Value = tuple(tuple(r) for r in job.rows)
        else:
            for i, r in enumerate(job.rows):
                for j, v in enumerate(r):
                    ws.Cells.Item(row + i, column + j).Value = v
    except Exception as exc:  # noqa: BLE001 - Excel said no (a protected sheet, a cell being edited)
        raise ValueError(f"Excel did not take it: {exc}") from None
    return f"wrote {job.cells} cell(s) into the open {job.path.name}; not saved yet (the user, or ctrl+s); the file as it was: {copy.name}"


def _free_name(path: Path) -> Path:
    n = 1
    while True:
        copy = path.with_name(f"{path.stem} (이전{'' if n == 1 else f' {n}'}){path.suffix}")
        if not copy.exists():
            return copy
        n += 1


def _copy_beside(path: Path) -> Path:
    copy = _free_name(path)
    shutil.copy2(path, copy)
    return copy


def write(job: Job) -> str:
    path = job.path
    if path.suffix.lower() in _PLAIN:
        return _write_csv(job)
    book = _open_in_excel(path) if path.exists() else None
    if book is not None:
        return _write_in_excel(book, job)
    openpyxl = _openpyxl()
    copy = None
    if path.exists():
        lost = _would_lose(path)
        if lost:
            raise ValueError(f"{path.name} has {lost}, which would be lost: open it in Excel, then call this again")
        wb = openpyxl.load_workbook(path, rich_text=True)  # words in bold or red inside a cell stay so
        if job.sheet and job.sheet not in wb.sheetnames:
            wb.create_sheet(job.sheet)
        ws = wb[job.sheet] if job.sheet else wb.worksheets[0]
    else:
        if path.suffix.lower() == ".xlsm":
            raise ValueError("a new file must be .xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        if job.sheet:
            ws.title = job.sheet
    first = ws[job.start]
    for i, r in enumerate(job.rows):
        for j, v in enumerate(r):
            _put(ws.cell(row=first.row + i, column=first.column + j), v)
    if path.exists():
        copy = _copy_beside(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~{path.stem}.triple{path.suffix}")
    try:
        wb.save(tmp)
        tmp.replace(path)  # whole or not at all
    finally:
        tmp.unlink(missing_ok=True)
    keep_write(path, copy)
    return f"wrote {job.cells} cell(s) into {path.name}" + (f"; the file as it was: {copy.name}" if copy else "") + (
        "; formulas are worked out when Excel opens it")


def _put(cell, v) -> None:
    """As Excel itself takes what is typed: a day is a day (it can be sorted and counted with), and after a ' it is only text."""
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v):
        try:
            v = datetime.date.fromisoformat(v)
        except ValueError:
            pass
        else:
            usual = cell.number_format
            cell.value = v
            cell.number_format = "yyyy-mm-dd" if usual in ("General", "@") else usual
            return
    if isinstance(v, str) and len(v) > 1 and v[0] == "'":
        cell.value = v[1:]
        cell.data_type, cell.quotePrefix = "s", True
        return
    cell.value = v


def _write_csv(job: Job) -> str:
    path = job.path
    rows = _read_csv(path) if path.exists() else []
    text, enc, between = _csv_kind(path) if path.exists() and path.stat().st_size else ("", "utf-8-sig", "\t" if path.suffix.lower() == ".tsv" else ",")
    if enc == "utf-8" and text.isascii():
        enc = "utf-8-sig"  # nothing says it is UTF-8 yet, and Korean Excel needs to be told
    letters, number = re.match(r"([A-Z]+)(\d+)", job.start).groups()
    column = 0
    for ch in letters:
        column = column * 26 + ord(ch) - 64
    column, top = column - 1, int(number) - 1
    for i, r in enumerate(job.rows):
        while len(rows) <= top + i:
            rows.append([])
        line = rows[top + i]
        line.extend([""] * (column + len(r) - len(line)))
        line[column:column + len(r)] = ["" if v is None else str(v)[1:] if re.match(r"'[\d=+-]", str(v)) else str(v) for v in r]
    copy = _copy_beside(path) if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    out = io.StringIO(newline="")
    csv.writer(out, delimiter=between).writerows(rows)
    try:
        raw = out.getvalue().encode(enc)
    except UnicodeEncodeError:  # an emoji in a cp949 file
        raw = out.getvalue().encode("utf-8-sig")
    tmp = path.with_name(f"~{path.stem}.triple{path.suffix}")
    try:
        tmp.write_bytes(raw)
        tmp.replace(path)  # whole or not at all
    finally:
        tmp.unlink(missing_ok=True)
    keep_write(path, copy)
    return f"wrote {job.cells} cell(s) into {path.name}" + (f"; the file as it was: {copy.name}" if copy else "")
