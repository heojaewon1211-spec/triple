"""Office files are zip files: a few kilobytes can hold gigabytes. Looked at before anything of it is unpacked."""

from __future__ import annotations

import zipfile
from pathlib import Path

MOST = 300_000_000  # of what shrank a lot; pictures and films in a file hardly shrink, and may be larger


def check(path: Path) -> None:
    """ValueError when the file would fill the memory. What is no zip file is for its own reader to tell."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return
    if sum(i.file_size for i in infos if i.file_size > 8 * max(1, i.compress_size)) > MOST or len(infos) > 100_000:
        raise ValueError(f"{path.name} holds far more than its size says, and would fill the memory: it was not opened")
