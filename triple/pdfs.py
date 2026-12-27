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
