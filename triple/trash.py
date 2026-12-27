"""The recycle bin: what is in it, and back to where it was.

Windows keeps two files for each thing that was deleted, in `$Recycle.Bin\\<the user>` of its drive: `$R...` is the thing itself, and
`$I...` says where it was, how large and when. Nothing is ever deleted here, and nothing that exists is written over.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import struct
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_GIVE = r"(?:다시\s*)?(?:되돌려|되살려|살려|복구해|복구시켜|복원해|복원시켜|꺼내)\s?(?:놔|놓아)?\s?(?:줘요|줘|주세요|줄래요?|봐)?$"
_WHEN = r"(?:(?:방금|아까|마지막으로|마지막에|실수로|잘못|내가|전에)\s*)*"
_LAST = re.compile(rf"^{_WHEN}(?:지운|삭제한|버린|지워진|삭제된)\s*(?P<what>파일|폴더|사진|문서|거|것|걸|게)(?:들)?(?:을|를)?\s*{_GIVE}")
_NAMED = re.compile(rf"^(?:휴지통(?:에서|에\s?있는|에\s?들어\s?있는)\s+|{_WHEN}(?:지운|삭제한|버린)\s+)(?P<name>\S.{{0,59}}?)(?:을|를)?\s*{_GIVE}")
_WHAT = re.compile(r"^휴지통(?:에|\s?안에|에는)?\s*(?:지금\s*)?(?:뭐가?|무엇이|무슨\s?(?:파일|거|것)이?|어떤\s?파일이?)\s*(?:들어\s?)?(?:있어|있지|있니|있나|있는지\s*(?:좀\s*)?(?:알려|보여|말해)\s?줘)요?$")


@dataclass(frozen=True)
class Gone:
    path: Path  # where it was
    at: dt.datetime
    size: int
    info: Path
    data: Path


def asked(said: str) -> tuple[str, str] | None:
    """("last", what it is called), ("named", its name) or ("list", ""), None when it is about none of these."""
    said = " ".join(said.split()).strip(" .!?~")
    hit = _LAST.match(said)
    if hit:
        return "last", hit["what"]
    if _WHAT.match(said):
        return "list", ""
    hit = _NAMED.match(said)
    return ("named", re.sub(r"\s*(?:파일|폴더)$", "", hit["name"]) or hit["name"]) if hit else None


def _me() -> str:
    """The user as Windows writes them (S-1-5-21-...)."""
    import ctypes
    from ctypes import wintypes as w

    advapi, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    advapi.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    advapi.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    kernel.LocalFree.argtypes = kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    token, size, text = w.HANDLE(), w.DWORD(), w.LPWSTR()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token)):
        raise OSError("Windows does not say who the user is")
    try:
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        room = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, room, size, ctypes.byref(size)) or \
                not advapi.ConvertSidToStringSidW(ctypes.cast(room, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.byref(text)):
            raise OSError("Windows does not say who the user is")
        try:
            return str(text.value)
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


def _bins() -> list[Path]:
    if sys.platform != "win32":
        return []
    import ctypes

    me, found = _me(), []
    for n in range(26):
        root = f"{chr(65 + n)}:\\"
        if ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3):
            own = Path(root, "$Recycle.Bin", me)
            if own.is_dir():
                found.append(own)
    return found


def _told(info: Path) -> Gone | None:
    """What one `$I` file says."""
    try:
        raw = info.read_bytes()
        version, size, at = struct.unpack_from("<QQQ", raw)
        name = raw[28:] if version == 2 else raw[24:544]  # Windows 10 and later write the length of the name before it
        path = name.decode("utf-16-le", "replace").split("\0", 1)[0]
        data = info.with_name("$R" + info.name[2:])
        if not path or version not in (1, 2) or not data.exists():
            return None
        when = dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=at // 10)
        return Gone(Path(path), when.astimezone().replace(tzinfo=None), size, info, data)
    except (OSError, struct.error, OverflowError, ValueError):
        return None


def items(bins: list[Path] | None = None) -> list[Gone]:
    """What is in the bin, the last deleted first."""
    found = [g for own in (_bins() if bins is None else bins) for info in own.glob("$I*") if (g := _told(info)) is not None]
    return sorted(found, key=lambda g: g.at, reverse=True)


def last(gone: list[Gone]) -> list[Gone]:
    """What was deleted together, last."""
    return [g for g in gone if gone[0].at - g.at < dt.timedelta(seconds=3)] if gone else []


def _bare(text: str) -> str:
    return re.sub(r"[\s_\-]", "", unicodedata.normalize("NFC", text)).casefold()


def named(gone: list[Gone], name: str) -> list[Gone]:
    """Those of that name; of one place, only the one deleted last."""
    want, seen, exact, part = _bare(name), set(), [], []
    for g in gone:
        where = str(g.path).casefold()
        if where in seen:
            continue
        own, stem = _bare(g.path.name), _bare(g.path.stem)
        if want in (own, stem, _bare(str(g.path))):
            exact.append(g)
        elif want and want in own:
            part.append(g)
        else:
            continue
        seen.add(where)
    return exact or part


def restore(these: list[Gone]) -> list[Path]:
    """Back where they were. Nothing is moved when one of the places is taken."""
    taken = [g.path for g in these if g.path.exists()]
    if taken:
        raise ValueError(f"{taken[0].name} is there again already ({taken[0].parent}): it is not written over")
    back = []
    for g in these:
        g.path.parent.mkdir(parents=True, exist_ok=True)
        os.rename(g.data, g.path)
        back.append(g.path)
        try:
            g.info.unlink()
        except OSError:  # Windows clears it away itself
            pass
    _look_again({p.parent for p in back})
    return back


def _look_again(folders: set[Path]) -> None:
    """Explorer shows them at once."""
    if sys.platform != "win32":
        return
    import ctypes

    shell = ctypes.windll.shell32
    for folder in folders:
        shell.SHChangeNotify(0x00001000, 0x0005, ctypes.c_wchar_p(str(folder)), None)  # SHCNE_UPDATEDIR, SHCNF_PATHW
    shell.SHUpdateRecycleBinIcon()


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:,.0f}{unit}"
        n /= 1024
    return f"{n:,.1f}GB"


def told(gone: list[Gone], most: int = 5) -> str:
    """For the user."""
    if not gone:
        return "휴지통이 비어 있어요."
    more = f" 외 {len(gone) - most}개" if len(gone) > most else ""
    return f"휴지통에 {len(gone)}개 있어요. 최근에 지운 것: " + ", ".join(g.path.name for g in gone[:most]) + more + "."


def table(gone: list[Gone], most: int = 60) -> str:
    """For Claude."""
    rows = [f"{g.path.name}\t{g.at:%Y-%m-%d %H:%M}\t{_size(g.size)}\t{g.path.parent}" for g in gone[:most]]
    return f"recycle bin: {len(gone)} item(s), the last deleted first" + "".join("\n" + r for r in rows) + (f"\n... and {len(gone) - most} more" if len(gone) > most else "")
