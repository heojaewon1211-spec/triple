"""Many files in one step: listing, moving and renaming without clicking through File Explorer.

Only inside the user's own folders (and on the other drives of this PC), never over an existing file, never deleting. One card asks before a
batch is moved, and the last batches can be undone (%APPDATA%\\triple\\file-moves.json).
"""

from __future__ import annotations

import fnmatch
import errno
import hashlib
import json
import os
import re
import shutil
import time
import unicodedata
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json
from .runtime import work_now

MAX_MOVES, MAX_LISTED, KEEP = 2000, 500, 20
_KOREAN = {"바탕화면": "Desktop", "바탕 화면": "Desktop", "다운로드": "Downloads", "문서": "Documents", "내 문서": "Documents",
           "사진": "Pictures", "음악": "Music", "동영상": "Videos", "비디오": "Videos"}


def moves_path() -> Path:
    return default_config_path().with_name("file-moves.json")


def _known(name: str) -> Path | None:
    """Desktop and the like, wherever Windows (or OneDrive) keeps them."""
    english = _KOREAN.get(name.strip(), name.strip())
    if english not in _KOREAN.values():
        return None
    if os.name == "nt":
        import winreg

        value = {"Desktop": "Desktop", "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "Documents": "Personal",
                 "Pictures": "My Pictures", "Music": "My Music", "Videos": "My Video"}[english]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0]))
        except OSError:
            pass
    return Path.home() / english


_NO_DATA = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information", "recovery", "boot", "perflogs"}


def _other_drive(path: Path) -> Path | None:
    """The root of the disk or stick `path` is on, unless it is the one with Windows: people keep their things on D: too."""
    if os.name != "nt" or not re.fullmatch(r"[A-Za-z]:", path.drive) or path.drive.casefold() == os.environ.get("SystemDrive", "C:").casefold():
        return None
    import ctypes

    root = path.drive + "\\"
    if ctypes.windll.kernel32.GetDriveTypeW(root) not in (2, 3):  # a stick, a disk; not a share, a CD, or nothing there
        return None
    return Path(root)


def _as_written(path: Path) -> Path:
    """`path` with the letters its name has on the disk: a Mac writes 한글 taken apart, which looks the same and is another name."""
    if path.exists() or path.parent == path:
        return path
    parent = _as_written(path.parent)
    want = unicodedata.normalize("NFC", path.name).casefold()
    try:
        return next((parent / n for n in os.listdir(parent) if unicodedata.normalize("NFC", n).casefold() == want), parent / path.name)
    except OSError:
        return parent / path.name


def _fits_windows(path: Path) -> None:
    """ValueError when Windows cannot have a file of that name (a ":" in it would even hide the words inside another file)."""
    for part in path.parts[1:]:
        bad = sorted(set(re.findall(r'[<>:"|?*\x00-\x1f]', part)))
        if bad:
            raise ValueError(f"{part!r}: Windows takes no {' '.join(bad)} in a name; choose another one")
        if part[-1:] in ". " and part not in (".", "..") or len(part) > 240 or re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)", part.split(".")[0].strip(), re.I):
            raise ValueError(f"{part[:60]!r}: Windows takes no such name; choose another one")


def resolve(text: str, home: Path | None = None) -> Path:
    """A path the user may mean ("다운로드", "다운로드/사진", "~/Desktop", a full path), inside their own folders."""
    text = str(text).strip().strip('"')
    if not text:
        raise ValueError("which folder or file?")
    if re.search(r"[\x00-\x1f]", text):
        raise ValueError("a path has no such letters in it")
    drive = re.match(r"([A-Za-z])(?::|\s?드라이브)(?=$|[\\/])", text) if home is None else None
    if drive:  # "D:", "D드라이브/사진"
        text = f"{drive[1]}:/" + text[drive.end():].lstrip("\\/")
    first, *rest = text.replace("\\", "/").split("/")
    base = _known(first) if home is None else (home / _KOREAN.get(first, first) if first in _KOREAN else None)
    path = base.joinpath(*rest) if base is not None else Path(os.path.expanduser(os.path.expandvars(text)))
    path = _as_written(Path(os.path.abspath(path))).resolve()
    own = [(home or Path.home()).resolve()]
    if home is None:
        own += [k.resolve() for k in (_known(n) for n in set(_KOREAN.values())) if k is not None]
    inside = next((o for o in own if path == o or o in path.parents), None)
    if inside is None and home is None:
        inside = _other_drive(path)
        if inside is not None and path != inside and path.relative_to(inside).parts[0].casefold() in _NO_DATA:
            inside = None
    if inside is None:
        raise ValueError(f"{path} is not in the user's own folders")
    hidden = [p for p in path.relative_to(inside).parts if p.startswith(".") or p.lower() == "appdata"]
    if hidden:
        raise ValueError(f"{path}: settings folders are left alone")
    return path


def listing(folder: str, pattern: str = "*", home: Path | None = None) -> str:
    path = resolve(folder, home)
    if not path.is_dir():
        return f"No folder {path}"
    rows = []
    for e in sorted(os.scandir(path), key=lambda e: e.name.casefold()):
        if fnmatch.fnmatch(e.name.casefold(), pattern.casefold()) and not e.name.startswith("."):
            try:
                st = e.stat()
            except OSError:
                continue
            if getattr(st, "st_file_attributes", 0) & 6:  # what Windows itself keeps there, and does not show (desktop.ini)
                continue
            size = "folder" if e.is_dir() else f"{st.st_size:,} B"
            rows.append(f"{e.name}\t{size}\t{time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
    more = f"\n... and {len(rows) - MAX_LISTED} more" if len(rows) > MAX_LISTED else ""
    return f"{path}: {len(rows)} item(s)\n" + "\n".join(rows[:MAX_LISTED]) + more


_COMING = {".crdownload", ".part", ".partial", ".tmp", ".download"}  # still on its way down
_PLACES = ("바탕화면", "다운로드", "문서")


def find(name: str, place: str = "", home: Path | None = None) -> Path:
    """The one file called `name` ("계약서", "보고서.pdf") in `place`, else on the desktop, in the downloads or the documents;
    the newest there for "". Raises ValueError when there is none, or several that it may be."""
    want, found, seen, end = re.sub(r"[\s_\-]", "", name).casefold(), [], set(), time.monotonic() + 1.5
    for where in [place] if place else _PLACES:
        root = resolve(where, home)
        for folder, inner, files in os.walk(root):
            depth = len(Path(folder).relative_to(root).parts)
            inner[:] = [] if depth >= 3 or not name else [d for d in inner if not d.startswith((".", "node_modules", "$"))]
            for f in files:
                path = Path(folder, f)
                if f.startswith((".", "~$")) or path.suffix.lower() in _COMING or f.lower() == "desktop.ini" or path in seen:
                    continue
                seen.add(path)
                bare, stem = (re.sub(r"[\s_\-]", "", part).casefold() for part in (f, path.stem))
                if not want:
                    found.append((0, path))
                elif want in (bare, stem):
                    found.append((0, path))
                elif want in bare:
                    found.append((1, path))
            if time.monotonic() > end:
                break
    if not found:
        raise ValueError(f"no file {name!r} in {place or ', '.join(_PLACES)}")
    if not want:
        return max((p for _, p in found), key=lambda p: p.stat().st_ctime if os.name == "nt" else p.stat().st_mtime)
    best = [p for rank, p in found if rank == min(r for r, _ in found)]
    if len(best) > 1:
        raise ValueError("more than one file it may be: " + "; ".join(map(str, best[:8])))
    return best[0]


def find_folder(name: str, home: Path | None = None) -> Path:
    """The one folder called `name` in the user's usual folders, the one nearest to them. ValueError when there is none, or several."""
    want, found, end = re.sub(r"[\s_\-]", "", unicodedata.normalize("NFC", name)).casefold(), [], time.monotonic() + 1.5
    for where in (*_PLACES, "사진", "음악", "동영상"):
        try:
            root = resolve(where, home)
        except ValueError:
            continue
        for folder, inner, _ in os.walk(root):
            depth = len(Path(folder).relative_to(root).parts)
            inner[:] = [d for d in inner if not d.startswith((".", "node_modules", "$"))]
            found += [(depth, Path(folder, d)) for d in inner if re.sub(r"[\s_\-]", "", unicodedata.normalize("NFC", d)).casefold() == want]
            if depth >= 3:
                inner[:] = []
            if time.monotonic() > end:
                break
    found = [(d, p) for i, (d, p) in enumerate(found) if p not in [q for _, q in found[:i]]]
    best = [p for d, p in found if d == min(e for e, _ in found)]
    if not best:
        raise ValueError(f"no folder {name!r} in {', '.join(_PLACES)}")
    if len(best) > 1:
        raise ValueError("more than one folder it may be: " + "; ".join(map(str, best[:8])))
    return best[0]


def plan(moves: list, home: Path | None = None) -> list[tuple[Path, Path]]:
    """Check a whole batch before anything moves. Raises ValueError naming the first problem."""
    if not isinstance(moves, list) or not moves:
        raise ValueError('moves must be a list like [{"from": "다운로드/a.pdf", "to": "문서/PDF/a.pdf"}]')
    if len(moves) > MAX_MOVES:
        raise ValueError(f"at most {MAX_MOVES} files at once")
    todo, targets, sources = [], set(), set()
    for m in moves:
        if not isinstance(m, dict) or not m.get("from") or not m.get("to"):
            raise ValueError(f"each move needs from and to: {m!r}")
        src, dst = resolve(m["from"], home), resolve(m["to"], home)
        if not src.exists():
            raise ValueError(f"no such file: {src}")
        if src.is_file() and src.suffix and not re.fullmatch(r"\.[A-Za-z][A-Za-z0-9]{0,9}", dst.suffix) and not dst.exists():  # "사진모음", which is not there yet: a folder; in the same place a new name
            dst = dst.with_name(dst.name + src.suffix) if dst.parent == src.parent and not str(m["to"]).endswith(("/", "\\")) else dst / src.name
        if dst.is_dir():
            dst = dst / src.name
        if src == dst:
            continue
        _fits_windows(dst)
        if src in sources:
            raise ValueError(f"{src} is moved twice")
        if src.is_dir() and src in dst.parents:
            raise ValueError(f"{src} cannot go into itself")
        if dst.exists() or str(dst).casefold() in targets:
            raise ValueError(f"already there: {dst} (nothing was moved)")
        sources.add(src)
        targets.add(str(dst).casefold())
        todo.append((src, dst))
    return todo


def _keep(done: list, made: list) -> None:
    path = moves_path()
    with locked(path):
        batches = read_json(path, [])
        batches.append({"id": time.time_ns(), "work": work_now(), "at": time.strftime("%Y-%m-%d %H:%M"), "moves": [[str(a), str(b)] for a, b in done],
                        "folders": [str(m) for m in made]})
        write_json(path, _latest(batches), None)


def _latest(batches: list) -> list:
    """What is kept: the last KEEP tasks, whole, however many files one of them wrote."""
    works = list(dict.fromkeys(b.get("work") or b["id"] for b in reversed(batches)))[:KEEP]
    return [b for b in batches if (b.get("work") or b["id"]) in works][-MAX_MOVES:]


def _mark(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def in_office(path: Path) -> bool:
    """Is it open in Excel, PowerPoint or Word? They keep a file beside it; Word leaves out the first letters."""
    return any(path.with_name("~$" + path.name[n:]).exists() for n in range(3 if path.suffix.lower() == ".docx" else 1))


def keep_write(path: Path, copy: Path | None) -> None:
    """A sheet, slides or Word file was written; `copy` is the file as it was (None: there was none)."""
    record = moves_path()
    try:
        batch = {"id": time.time_ns(), "work": work_now(), "at": time.strftime("%Y-%m-%d %H:%M"), "moves": [], "folders": [],
                 "wrote": [str(path), str(copy) if copy else "", _mark(path)]}
        with locked(record):
            write_json(record, _latest([*read_json(record, []), batch]), None)
    except (OSError, RuntimeError):  # it is written all the same; only 되돌리기 is not offered
        pass


def keep_new(paths: list[Path], folders: list[Path] = ()) -> None:
    """These files are new, made in one go (and the folders for them): 되돌리기 takes them away again."""
    record = moves_path()
    try:
        batch = {"id": time.time_ns(), "work": work_now(), "at": time.strftime("%Y-%m-%d %H:%M"), "moves": [], "folders": [str(f) for f in folders],
                 "made": [[str(p), _mark(p)] for p in paths]}
        with locked(record):
            write_json(record, _latest([*read_json(record, []), batch]), None)
    except (OSError, RuntimeError):
        pass


def _unmake(batch: dict) -> tuple[list[str], list[str]]:
    """(gone again, left alone because somebody changed it or has it open)."""
    gone, left = [], []
    for name, mark in batch["made"]:
        path = Path(name)
        try:
            if path.exists():
                if _mark(path) != mark:
                    raise OSError("changed since")
                path.unlink()
            gone.append(name)
        except OSError:
            left.append(name)
    for folder in batch.get("folders", []):
        try:
            os.rmdir(folder)  # only when empty
        except OSError:
            pass
    return gone, left


def _undo_write(path: str, copy: str, mark: str) -> str:
    """The file as it was before Triple wrote it, unless somebody changed it since."""
    file = Path(path)
    try:
        if not file.exists() or _mark(file) != mark:
            return f"Error: {file.name} was changed since: it stays as it is" + (f"; the earlier one is {Path(copy).name}" if copy else "")
        if in_office(file):
            return f"Error: {file.name} is open: close it first"
        if not copy:
            file.unlink()  # Triple made it, and nobody has touched it
        elif Path(copy).exists():
            os.replace(copy, file)
        else:
            return f"Error: the earlier {file.name} is not there any more"
    except OSError as exc:
        return f"Error: {file.name} could not be put back: {exc}"
    return "put back 1 file(s)"


def _move(src: Path, dst: Path) -> None:
    """Renamed, or nothing happened. Only on another drive is it a copy, and then the original goes last."""
    try:
        os.rename(src, dst)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV and getattr(exc, "winerror", 0) != 17:
            raise  # in use, no permission: a copy would leave half of it behind
    try:
        shutil.copytree(src, dst, symlinks=True) if src.is_dir() else shutil.copy2(src, dst)
    except OSError:
        shutil.rmtree(dst, ignore_errors=True) if dst.is_dir() else dst.unlink(missing_ok=True)
        raise
    try:
        shutil.rmtree(src) if src.is_dir() else src.unlink()
    except OSError as exc:
        if src.is_file():  # still whole where it was
            dst.unlink(missing_ok=True)
            raise
        raise OSError(f"copied to {dst}, but the original could not be removed: {exc}") from None


def carry_out(todo: list[tuple[Path, Path]], should_stop=lambda: False) -> str:
    done, made, problem = [], [], ""
    for src, dst in todo:
        if should_stop():
            problem = "the user stopped it"
            break
        try:
            for folder in reversed([p for p in (dst.parent, *dst.parent.parents) if not p.exists()]):
                folder.mkdir()
                made.append(folder)
            if dst.exists():  # appeared since the plan was checked
                raise FileExistsError(f"already there: {dst}")
            _move(src, dst)
        except OSError as exc:
            problem = f"{src.name}: {exc}"
            break
        done.append((src, dst))
    if done:
        _keep(done, made)
    said = f"moved {len(done)} of {len(todo)} file(s); undo_files puts them back"
    return f"Error: {problem}; {said}" if problem else said


def last_batch() -> int | None:
    try:
        return json.loads(moves_path().read_text(encoding="utf-8"))[-1]["id"]
    except (OSError, ValueError, LookupError, TypeError):
        return None


def undo(batch_id: int | None = None) -> str:
    """Put the last batch back where it was (only that one, when `batch_id` says which)."""
    path = moves_path()
    with locked(path):
        batches = read_json(path, [])
        if not batches:
            return "Nothing to undo."
        if batch_id is not None and batches[-1].get("id") != batch_id:
            return "Error: those files were put back already, or others were moved since"
        batch = batches.pop()
        said, left = _put_back(batch)
        write_json(path, [*batches, left] if left else batches, None)
    return said


def undo_work(work: str) -> tuple[int, list[str], list[str]]:
    """Everything one request wrote and moved, its helpers included, back as it was before it, the last first: how many
    files went back, the names of what stays because it was changed since, and of what stands open in a program."""
    path, back, changed, opened = moves_path(), set(), [], []
    with locked(path):
        kept = []
        for batch in reversed(read_json(path, [])):
            if batch.get("work") != work:
                kept.append(batch)
                continue
            if batch.get("made"):
                gone, stay = _unmake(batch)
                back |= set(gone)
                changed += stay
                continue
            wrote = batch["wrote"][0] if batch.get("wrote") else ""
            if wrote in opened:  # written twice: the later one has to go back first
                kept.append(batch)
                continue
            said, left = _put_back(batch)
            if wrote:
                if said.startswith("Error"):
                    (opened if left else changed).append(wrote)
                else:
                    back.add(wrote)
            else:
                stayed = (left or {}).get("moves", [])
                changed += [dst for _, dst in stayed]
                back |= {src for src, dst in batch["moves"] if [src, dst] not in stayed}
            if left:
                kept.append(left)
        write_json(path, kept[::-1], None)
    return len(back - {*changed, *opened}), *([Path(p).name for p in dict.fromkeys(names)] for names in (changed, opened))


def wrote_for(work: str) -> bool:
    return bool(work) and any(b.get("work") == work for b in read_json(moves_path(), []))


def _put_back(batch: dict) -> tuple[str, dict | None]:
    """What is said, and what of the batch can still be tried again."""
    if batch.get("wrote"):
        said = _undo_write(*batch["wrote"])
        gone = not said.startswith("Error") or "changed since" in said or "not there" in said
        return said, None if gone else batch
    if batch.get("made"):
        gone, stay = _unmake(batch)
        if not gone:
            return f"Error: {Path(stay[0]).name} was changed since, or is open: it stays as it is", None
        return f"put back {len(gone)} file(s)" + (f"; {len(stay)} could not go back" if stay else ""), None
    back, left = 0, []
    for src, dst in reversed(batch["moves"]):
        try:
            if os.path.exists(src) or not os.path.exists(dst):
                raise OSError("changed since")
            os.makedirs(os.path.dirname(src), exist_ok=True)
            _move(Path(dst), Path(src))
            back += 1
        except OSError:
            left.append([src, dst])
    for folder in reversed(batch.get("folders", [])):
        try:
            os.rmdir(folder)  # only when empty
        except OSError:
            pass
    return (f"put back {back} file(s)" + (f"; {len(left)} could not go back" if left else ""),
            {**batch, "moves": left[::-1]} if left else None)
