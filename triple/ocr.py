"""Reading the words in a picture of the screen with Windows' own text recognition: on this PC, no cost.

For what has no names of its own: games, pictures, remote desktops, drawn buttons. Windows reads the
languages installed on the PC (Korean on a Korean Windows). Everything here says nothing found, never
fails, when Windows cannot do it.
"""

from __future__ import annotations

import asyncio
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

_worker: ThreadPoolExecutor | None = None


@dataclass(frozen=True)
class Line:
    text: str
    rect: tuple[int, int, int, int]

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


def available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        from winrt.windows.media.ocr import OcrEngine

        return OcrEngine.try_create_from_user_profile_languages() is not None
    except Exception:  # noqa: BLE001 - the package or the language is not there
        return False


def _recognize(img) -> list[Line]:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        return []
    scale = 2 if max(img.size) <= 900 else 1  # small print is read better enlarged
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale))
    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                    img.width, img.height)

    async def go():
        return await engine.recognize_async(bitmap)

    lines = []
    for line in asyncio.run(go()).lines:
        boxes = [w.bounding_rect for w in line.words]
        if not boxes:
            continue
        rect = (min(b.x for b in boxes), min(b.y for b in boxes),
                max(b.x + b.width for b in boxes), max(b.y + b.height for b in boxes))
        lines.append(Line(line.text, tuple(round(v / scale) for v in rect)))
    return lines


def warm() -> None:
    """The first picture of all takes one to four seconds, every later one a third of one: so that is done before it is needed."""
    if sys.platform == "win32":
        from PIL import Image

        threading.Thread(target=read, args=(Image.new("RGB", (120, 40), "white"),), name="triple-ocr-warm", daemon=True).start()


def read(img) -> list[Line]:
    """The lines of text in a PIL picture, with their places in it."""
    global _worker
    if sys.platform != "win32":
        return []
    if _worker is None:
        _worker = ThreadPoolExecutor(1, thread_name_prefix="triple-ocr")  # away from the server's event loop
    try:
        return _worker.submit(_recognize, img).result(10)
    except Exception:  # noqa: BLE001 - not here, or this picture cannot be read
        return []


def matching(lines: list[Line], want: str) -> list[Line]:
    """Lines that hold `want`; Windows puts odd spaces into Korean, so spaces do not count."""
    key = re.sub(r"\s+", "", want).casefold()
    hits = [ln for ln in lines if key and key in re.sub(r"\s+", "", ln.text).casefold()]
    exact = [ln for ln in hits if re.sub(r"\s+", "", ln.text).casefold() == key]
    return exact or hits
