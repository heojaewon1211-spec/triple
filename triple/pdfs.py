"""A PDF read as text, page by page, without opening it (2.8.0). A page that is only a scan is read with Windows' own text recognition.

pypdf (BSD-3-Clause) finds the text. A long contract is a few thousand letters here, and a picture for Claude for every page otherwise.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

MAX_READ = 20000
_SCANS = 12  # pages that are pictures, read in one go: half a second each
_BIGGEST = 2400  # Windows reads no larger picture on some PCs, and print is well readable at that


def _open(path: Path):
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError:
        raise ValueError('PDF files need pypdf: pip install -e ".[windows]"') from None
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # what is odd in a file is not the user's to read
    try:
        pdf = PdfReader(str(path))
        if pdf.is_encrypted and not pdf.decrypt(""):
            raise ValueError(f"{path.name} is protected with a password: the user opens it")
        len(pdf.pages)
    except (ValueError, PermissionError):
        raise
    except (PyPdfError, OSError, KeyError, TypeError, AttributeError, RecursionError, NotImplementedError, ImportError) as exc:
        raise ValueError(f"{path.name} cannot be read (damaged, or no PDF?): {type(exc).__name__}") from None
    return pdf


def _tidy(text: str) -> str:
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.replace("\0", "").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _like_a_table(text: str) -> bool:
    lines = [line for line in text.splitlines() if line]
    return len(lines) >= 12 and sum(len(line) <= 14 for line in lines) > 0.6 * len(lines)


def _words(page) -> str:
    try:
        text = _tidy(page.extract_text() or "")
    except Exception:  # noqa: BLE001 - a font or a page that is not as it should be: this page alone
        return ""
    if not _like_a_table(text):
        return text
    try:  # the cells stand below one another: read by their places instead
        wide = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False, layout_mode_scale_weight=2.0) or ""
    except Exception:  # noqa: BLE001
        return text
    lines = [re.sub(r"\s{2,}", " | ", line.strip()) for line in wide.splitlines() if line.strip()]
    return "\n".join(lines) if sum(map(len, lines)) >= 0.8 * len(text) else text


def _scanned(page) -> str:
    """What stands in the largest picture of the page."""
    from . import ocr

    try:
        pictures = [p.image for p in page.images if p.image is not None]
        picture = max(pictures, key=lambda p: p.width * p.height, default=None)
        if picture is None or min(picture.size) < 200:
            return ""
        picture = picture.convert("RGB")
        if page.rotation:
            picture = picture.rotate(-page.rotation, expand=True)
        picture.thumbnail((_BIGGEST, _BIGGEST))
        return "\n".join(line.text for line in ocr.read(picture))
    except Exception:  # noqa: BLE001 - a kind of picture nobody here can open
        return ""


def _has_picture(page) -> bool:
    try:
        return len(page.images) > 0
    except Exception:  # noqa: BLE001
        return False


def read(path: Path, first: int = 1, last: int = 10 ** 9) -> str:
    pdf = _open(path)
    count = len(pdf.pages)
    if first > count:
        raise ValueError(f"{path.name} has only {count} page(s)")
    out, size, scans, unread = [f"{path.name}: {count} page(s)"], 0, 0, []
    for n in range(first, min(last, count) + 1):
        page = pdf.pages[n - 1]
        text, how = _words(page), ""
        if len(re.sub(r"\W", "", text)) < 20 and _has_picture(page):
            if scans == _SCANS:
                out.append(f'... more, scanned; go on with paragraphs "{n}-"')
                break
            scans += 1
            seen = _scanned(page)
            if len(seen) > len(text):
                text, how = seen, " (scanned: letters may be wrong)"
            elif not text:
                unread.append(n)
                continue
        if size and size + len(text) > MAX_READ:
            out.append(f'... more; go on with paragraphs "{n}-"')
            break
        size += len(text)
        out.append(f"page {n}{how}:\n{text[:MAX_READ]}" if text else f"page {n}: empty")
    if unread:
        out.append(f"Only pictures, not readable as text: page {', '.join(map(str, unread))}. Open the file and look at them if they matter.")
    return "\n".join(out)


# making new ones (2.9.0): the files given stay as they are ------------------------------------------------------------
KINDS = ("merge", "extract", "split", "rotate", "to_pdf")
_OFFICE = {".doc": "Word", ".docx": "Word", ".rtf": "Word", ".xls": "Excel", ".xlsx": "Excel", ".xlsm": "Excel", ".ppt": "PowerPoint", ".pptx": "PowerPoint"}


def pages_of(said: str, count: int) -> list[int]:
    """[1, 2, 3, 7] for "1-3, 7"; "3-" goes to the end, "last" is the last one."""
    out: list[int] = []
    for part in re.split(r"[,\s]+", re.sub(r"\s*[-~–]\s*", "-", str(said).strip())):
        hit = re.fullmatch(r"(\d+|last)(-)?(\d+|last)?", part.removesuffix("쪽").removesuffix("페이지"))
        if not hit or bool(hit[3]) and not hit[2]:
            raise ValueError(f"which pages? {said!r}: 1-3, 7 for example")
        first = count if hit[1] == "last" else int(hit[1])
        last = (count if hit[3] in (None, "last") else int(hit[3])) if hit[2] else first
        if not 1 <= first <= last <= count:
            raise ValueError(f"it has {count} page(s), not {part}")
        out += range(first, last + 1)
    return out


def _free(folder: Path, stem: str) -> Path:
    n = 1
    while (path := folder / f"{stem}{'' if n == 1 else f' ({n})'}.pdf").exists():
        n += 1
    return path


def _save(pages: list, path: Path) -> Path:
    from pypdf import PdfWriter

    out, tmp = PdfWriter(), path.with_name(f"~{path.stem}.triple.pdf")
    try:
        for page in pages:
            out.add_page(page)
        with tmp.open("wb") as f:
            out.write(f)
        tmp.replace(path)  # whole or not at all
    finally:
        tmp.unlink(missing_ok=True)
    return path


def make(kind: str, paths: list[Path], pages: str = "", name: str = "", turn: int = 90) -> list[Path]:
    """The new files, beside the first one given. ValueError, in words, where it cannot be done."""
    if kind not in KINDS:
        raise ValueError(f"{kind!r}: one of {', '.join(KINDS)}")
    if kind == "merge" and len(paths) < 2:
        raise ValueError("two files or more are needed to make one of them")
    if kind != "merge" and len(paths) != 1:
        raise ValueError("one file at a time")
    first = paths[0]
    stem = re.sub(r"(?i)\.pdf$", "", name.strip())
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', stem) or stem.startswith("."):
        raise ValueError(f"a file cannot be called {name!r}")
    if kind == "to_pdf":
        return [_office_to_pdf(first, _free(first.parent, stem or first.stem))]
    books = [_open(p) for p in paths]
    every = list(books[0].pages)
    if kind == "merge":
        return [_save([page for book in books for page in book.pages], _free(first.parent, stem or f"{first.stem} (합침)"))]
    if kind == "split":
        if len(every) < 2:
            raise ValueError(f"{first.name} has only one page")
        if len(every) > 300:
            raise ValueError(f"{first.name} has {len(every)} pages: extract what is needed instead")
        wide = len(str(len(every)))
        return [_save([page], _free(first.parent, f"{stem or first.stem} {n:0{wide}d}쪽")) for n, page in enumerate(every, 1)]
    those = pages_of(pages, len(every)) if pages.strip() else []
    if kind == "extract":
        if not those:
            raise ValueError("which pages?")
        return [_save([every[n - 1] for n in those], _free(first.parent, stem or f"{first.stem} {pages.strip()}쪽".replace("쪽쪽", "쪽")))]
    if turn % 360 not in (90, 180, 270):
        raise ValueError("turn by 90, 180 or 270")
    for n in those or range(1, len(every) + 1):
        every[n - 1].rotate(turn)
    return [_save(every, _free(first.parent, stem or f"{first.stem} (돌림)"))]


def _office_to_pdf(path: Path, to: Path) -> Path:
    """Made by the program the user has: Office itself, or LibreOffice."""
    program = _OFFICE.get(path.suffix.lower())
    if program is None:
        raise ValueError(f"{path.suffix or path.name} cannot be made a PDF here" + (": open it in Hangul and save it as PDF there" if path.suffix.lower() in (".hwp", ".hwpx") else ""))
    try:
        _by_office(program, path, to)
    except OSError as exc:
        if not _by_libreoffice(path, to):
            raise ValueError(f"{program} did not make a PDF of {path.name}: {exc}") from None
    if not to.exists():
        raise ValueError(f"no PDF of {path.name} came")
    return to


def _by_office(program: str, path: Path, to: Path) -> None:
    """In a program of its own that nobody sees; no macro runs, and nothing is asked (a password: it fails). OSError when it cannot."""
    import sys

    if sys.platform != "win32":
        raise OSError("Office is on Windows")
    app = None
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        app = comtypes.client.CreateObject(f"{program}.Application", dynamic=True)
        app.AutomationSecurity = 3
        mine = program != "PowerPoint" or app.Presentations.Count == 0  # there is only one PowerPoint: the user's may be it
        app.DisplayAlerts = 1 if program == "PowerPoint" else 0
        if program == "Word":
            doc = app.Documents.Open(str(path), False, True, False, " ")  # a wrong password: an error instead of a question
            doc.ExportAsFixedFormat(str(to), 17)
            doc.Close(0)
        elif program == "Excel":
            doc = app.Workbooks.Open(str(path), 0, True, 5, " ")
            doc.ExportAsFixedFormat(0, str(to))
            doc.Close(False)
        else:
            doc = app.Presentations.Open(str(path), True, False, False)
            doc.SaveAs(str(to), 32)
            doc.Close()
        if not mine:
            app = None
    except Exception as exc:  # noqa: BLE001 - not installed, or it does not open the file
        raise OSError(f"{type(exc).__name__}: {str(exc)[:120]}") from None
    finally:
        try:
            if app is not None and (program != "PowerPoint" or app.Presentations.Count == 0):
                app.Quit()
        except Exception:  # noqa: BLE001 - gone already
            pass


def _by_libreoffice(path: Path, to: Path) -> bool:
    import shutil
    import subprocess
    import tempfile

    office = shutil.which("soffice") or next((p for p in (r"C:\Program Files\LibreOffice\program\soffice.exe",) if Path(p).exists()), "")
    if not office:
        return False
    with tempfile.TemporaryDirectory() as own:
        try:
            subprocess.run([office, f"-env:UserInstallation={Path(own, 'p').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", own, str(path)],
                           capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            shutil.move(str(Path(own, path.stem + ".pdf")), to)
        except (OSError, subprocess.SubprocessError):
            return False
    return True


_FILE = r"(?P<{0}>\S.{{0,59}}?\.{1})"
_DO = r"(?:\s?(?:줘요?|주세요|주라|봐))?"
_SAID = (
    ("merge", re.compile(rf"^{_FILE.format('a', 'pdf')}\s?(?:이랑|랑|하고|과|와|,)\s*{_FILE.format('b', 'pdf')}\s?(?:을|를)?\s*(?:하나로\s*)?(?:합쳐|합치기|묶어|붙여){_DO}$", re.I)),
    ("extract", re.compile(rf"^{_FILE.format('a', 'pdf')}\s?(?:에서|의)?\s*(?P<p>\d+(?:\s?[-~]\s?\d+)?(?:\s?,\s?\d+(?:\s?[-~]\s?\d+)?)*)\s?(?:쪽|페이지|장)(?:만|을|를)?\s*(?:따로\s*)?(?:뽑아|빼|추출해|저장해){_DO}$", re.I)),
    ("split", re.compile(rf"^{_FILE.format('a', 'pdf')}\s?(?:을|를)?\s*(?:한\s?(?:장|쪽|페이지)씩|쪽마다|페이지별로|낱장으로)\s*(?:나눠|쪼개|분리해){_DO}$", re.I)),
    ("rotate", re.compile(rf"^{_FILE.format('a', 'pdf')}\s?(?:을|를)?\s*(?P<t>오른쪽|왼쪽|시계\s?방향|반시계\s?방향|거꾸로|180도|90도)(?:으로|로)?\s*(?:돌려|회전해|회전시켜){_DO}$", re.I)),
    ("to_pdf", re.compile(rf"^{_FILE.format('a', '(?:docx?|xlsx?|pptx?)')}\s?(?:을|를)?\s*pdf\s?(?:로|파일로)\s*(?:바꿔|변환해|만들어|저장해|내보내){_DO}$", re.I)),
)


def asked(said: str) -> dict | None:
    """{"kind", "files", "pages", "turn"} in "계약서.pdf 1-3쪽만 뽑아줘"; None for anything else."""
    said = " ".join(said.split()).strip(".!~ ")
    for kind, pattern in _SAID:
        hit = pattern.match(said)
        if hit:
            got = hit.groupdict()
            turn = {"왼쪽": 270, "반시계방향": 270, "거꾸로": 180, "180도": 180}.get(re.sub(r"\s", "", got.get("t") or ""), 90)
            return {"kind": kind, "files": [got["a"], *([got["b"]] if got.get("b") else [])], "pages": re.sub(r"\s", "", got.get("p") or "").replace("~", "-"), "turn": turn}
    return None
