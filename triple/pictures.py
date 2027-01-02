"""Picture files made smaller, turned, saved as another kind or without what is hidden in them, without a picture program (2.10.0). Pillow does it.

What is there is never changed: the new picture stands beside it. It always stands upright as the camera meant it, and its colours stay those of its profile.
2.10.1: the HEIC of an iPhone or a Galaxy is read as well (by pi-heif, in triple/phonephoto.py), and so is AVIF. They are not made here: what becomes of them is a JPG.
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import re
import subprocess
import warnings
from pathlib import Path

MOST = 300  # pictures in one go
_SAVES = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF", "bmp": "BMP", "tiff": "TIFF", "pdf": "PDF"}
_ALSO = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff", "피디에프": "pdf", "제이피지": "jpg", "피엔지": "png", "웹피": "webp"}
PICTURES = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
_PHONE = {".heic", ".heif", ".hif", ".avif"}  # read, and never made
_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs", b"mif1", b"msf1", b"avif", b"avis"}  # the same by what stands in the file
_USUAL = 1920  # "make it smaller", without a number: fine on a screen and in a message
_ORIENTATION, _PLACE = 0x0112, 0x8825
_TOLD = {0x010E, 0x010F, 0x0110, 0x0131, 0x0132, 0x013B, 0x8298, 0x8769, _PLACE}  # what it shows, the camera, the program, when, who, whose, how it was lit, where


def kind_of(said: str) -> str:
    """"jpg" for "JPEG", ".jpg" or "jpg"; "" for nothing. ValueError for a kind that cannot be made."""
    want = str(said).strip().lower().lstrip(".")
    want = _ALSO.get(want, want)
    if want and want not in _SAVES:
        raise ValueError(f"{said!r}: one of {', '.join(_SAVES)}" + (" (HEIC and AVIF are read here, not made)" if "." + want in _PHONE else ""))
    return want


def size_of(said: str) -> tuple[str, float]:
    """("percent", 50), ("long", 1920), ("wide", 800), ("high", 600), ("bytes", 2000000) or ("", 0) for nothing."""
    said = re.sub(r"[\s,]", "", str(said).lower())
    if not said:
        return "", 0
    if said in ("small", "작게", "줄여"):
        return "long", _USUAL
    if said in ("half", "절반", "반"):
        return "percent", 50
    hit = re.fullmatch(r"(\d+(?:\.\d+)?)(%|퍼센트|프로|kb|mb|k|m|킬로(?:바이트)?|메가(?:바이트)?)", said)
    if hit:
        n, unit = float(hit[1]), hit[2]
        if unit in ("%", "퍼센트", "프로"):
            if not 1 <= n < 100:
                raise ValueError("between 1% and 99%: a picture is not made larger here")
            return "percent", n
        if n <= 0:
            raise ValueError("how large may it be?")
        return "bytes", n * (1000 if unit[0] in "k킬" else 1_000_000)
    hit = re.fullmatch(r"(가로|너비|폭|세로|높이|긴변|w|h|wide|high|long)?(\d{1,5})(px|픽셀)?", said)
    if not hit or int(hit[2]) < 8:
        raise ValueError(f"what size is {said!r}? 50%, 1920 (the longer side), 가로800, 세로600 or 2MB")
    return {"가로": "wide", "너비": "wide", "폭": "wide", "w": "wide", "wide": "wide", "세로": "high", "높이": "high", "h": "high", "high": "high"}.get(hit[1] or "", "long"), int(hit[2])


def _phone_photo(path: Path, kind: str):
    """A HEIC or an AVIF, upright. It is read in a process of its own: see triple/phonephoto.py."""
    from PIL import Image

    from . import phonephoto
    from .where import python_here

    places = {str(Path(spec.origin).parent.parent) for spec in map(importlib.util.find_spec, ("PIL", "pi_heif")) if spec and spec.origin}
    try:
        done = subprocess.run([python_here(), "-I", phonephoto.__file__, str(path), *sorted(places)], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError(f"{path.name} took more than two minutes to read") from None
    if done.returncode == phonephoto.NOT_THERE:
        raise ValueError(f"{path.name}: {kind} pictures cannot be opened with what is installed here. Open it in Windows' own Photos and save a copy as JPG, or set the iPhone to 설정 > 카메라 > 포맷 > 높은 호환성")
    head, _, points = done.stdout.partition(b"\n")
    try:
        told = json.loads(head) if done.returncode == 0 else {}
        frames = told["frames"]
        img = Image.frombytes(told["mode"], tuple(told["size"]), points) if frames == 1 else None
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"{path.name} cannot be read (damaged, much too large, or no picture?)") from None
    if img is None:
        raise ValueError(f"{path.name} moves or has {frames} pictures in it: changing it here would keep only one of them")
    img.format = told["format"]
    img.info |= {k: base64.b64decode(told[k]) for k in ("exif", "icc_profile") if told[k]}
    return img


def _open(path: Path):
    from PIL import Image, UnidentifiedImageError

    with open(path, "rb") as file:
        head = file.read(12)
    if head[4:8] == b"ftyp" and head[8:] in _BRANDS:  # by what it is: a HEIC is often named .jpg
        return _phone_photo(path, "AVIF" if head[8:11] == b"avi" else "HEIC")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            img = Image.open(path)
            frames = getattr(img, "n_frames", 1)
            if frames > 1 and img.format != "MPO":  # (a phone keeps a second picture in some JPEGs: the first is the photo)
                raise ValueError(f"{path.name} moves or has {frames} pictures in it: changing it here would keep only one of them")
            img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, EOFError) as exc:
        raise ValueError(f"{path.name} cannot be read (damaged, much too large, or no picture?): {type(exc).__name__}") from None
    except OSError as exc:
        if isinstance(exc, PermissionError | FileNotFoundError):
            raise
        raise ValueError(f"{path.name} is damaged: {exc}") from None
    return img


def _plain(img):
    """In a way that can be made smaller and saved as anything: no palette, no 16 bits."""
    if img.mode in ("1", "P", "PA"):
        return img.convert("RGBA" if "transparency" in img.info or img.mode == "PA" else "L" if img.mode == "1" else "RGB")
    if img.mode.startswith("I;16"):
        return img.convert("I").point(lambda v: v / 256).convert("L")
    return img if img.mode in ("L", "LA", "RGB", "RGBA", "CMYK") else img.convert("RGB")


def _fit(img, how: str, n: float):
    from PIL import Image

    wide, high = img.size
    by = {"percent": n / 100, "long": n / max(img.size), "wide": n / wide, "high": n / high}.get(how, 1.0)
    if by >= 1:
        return img
    return img.resize((max(1, round(wide * by)), max(1, round(high * by))), Image.Resampling.LANCZOS)


def _packed(img, kind: str, hidden: dict, quality: int) -> bytes:
    from PIL import Image

    more = dict(hidden)
    if kind in ("jpg", "pdf", "bmp") and img.mode in ("RGBA", "LA"):  # these have nothing to see through: white behind it
        under = Image.new("RGB", img.size, "white")
        under.paste(img.convert("RGBA"), mask=img.getchannel("A"))
        img = under
    if img.mode == "CMYK" and kind not in ("jpg", "tiff", "pdf"):
        img = img.convert("RGB")
        more.pop("icc_profile", None)  # it was for print
    if kind == "jpg":
        more |= {"quality": quality, "optimize": True, "progressive": True}
    elif kind == "webp":
        more |= {"quality": quality, "method": 4}
    elif kind == "png":
        more |= {"optimize": True}
    elif kind == "tiff":
        more |= {"compression": "tiff_lzw"}
    elif kind == "pdf":
        more = {"resolution": max(72.0, max(img.size) / 11.7), "quality": quality}  # as large as a sheet of A4
    elif kind in ("gif", "bmp"):
        more = {}
    out = io.BytesIO()
    img.save(out, _SAVES[kind], **more)
    return out.getvalue()


def _under(img, kind: str, hidden: dict, most: float, name: str) -> tuple[bytes, tuple[int, int]]:
    """Not more than `most` bytes: a little less fine first, then smaller."""
    size = img
    for _ in range(12):
        data = b""
        for quality in (88, 78, 68) if kind in ("jpg", "webp", "pdf") else (0,):
            data = _packed(size, kind, hidden, quality)
            if len(data) <= most:
                return data, size.size
        by = max(0.3, min(0.9, (most / len(data)) ** 0.5 * 0.97))
        if min(size.size) * by < 16:
            break
        size = _fit(img, "long", max(size.size) * by)
    raise ValueError(f"{name} cannot be made that small")


def _hidden(img, strip: bool) -> dict:
    """What goes along: the colour profile always; when and with what it was taken, unless it is to go."""
    from PIL import Image

    kept = {"icc_profile": img.info["icc_profile"]} if img.info.get("icc_profile") else {}
    if strip:
        for other in set(img.info) - {"icc_profile", "transparency", "gamma", "dpi"}:  # a comment, for one, is written again by itself
            del img.info[other]
        return kept
    exif = Image.Exif()
    exif.load(img.getexif().tobytes())  # one of its own: how the camera was held is still needed
    for tag in set(exif) - _TOLD:  # how it lay (it stands upright now), and how a TIFF was packed
        del exif[tag]
    if len(exif):
        kept["exif"] = exif.tobytes()
    return kept


def _bare_jpeg(data: bytes, held: int = 1) -> bytes:
    """A JPEG without all that was written about it, and without a second picture behind it. Nothing is packed anew.
    held: how the camera was held (2 to 8) is the one note written in again, or a photo taken upright would lie on its side."""
    out, at = bytearray(data[:2]), 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            raise ValueError("this JPEG is damaged")
        mark = data[at + 1]
        if mark == 0xFF:  # filled up
            at += 1
            continue
        if mark == 0xD9:
            break
        end = at + 2 + int.from_bytes(data[at + 2:at + 4], "big")
        told = 0xE1 <= mark <= 0xEF and mark != 0xEE and not (mark == 0xE2 and data[at + 4:at + 15] == b"ICC_PROFILE") or mark == 0xFE
        if not told:
            out += data[at:end]
        at = end
        if mark == 0xDA:  # the picture itself, up to the next mark
            while at + 1 < len(data) and not (data[at] == 0xFF and data[at + 1] not in (0, *range(0xD0, 0xD8))):
                at = data.find(b"\xff", at + 1)
                if at < 0:
                    at = len(data)
            out += data[end:at]
    if held != 1:
        at = 2
        while out[at:at + 2] == b"\xff\xe0":
            at += 2 + int.from_bytes(out[at + 2:at + 4], "big")
        out[at:at] = b"\xff\xe1\x00\x22Exif\0\0II*\0\x08\0\0\0\x01\0\x12\x01\x03\0\x01\0\0\0" + bytes([held]) + bytes(7)
    return bytes(out + b"\xff\xd9")


def where_taken(path: Path) -> bool:
    """Does the picture tell the place it was taken at?"""
    from PIL import Image

    with Image.open(path) as img:
        return bool(img.getexif().get_ifd(_PLACE)) or b"GPSLatitude" in bytes(str(img.info.get("xmp", "")), "utf-8", "ignore")


def _free(folder: Path, stem: str, suffix: str) -> Path:
    n = 1
    while (path := folder / f"{stem}{'' if n == 1 else f' ({n})'}{suffix}").exists():
        n += 1
    return path


def _told(size: tuple[int, int], count: int) -> str:
    return f"{size[0]}x{size[1]}, " + (f"{count / 1_000_000:.1f} MB" if count >= 1_000_000 else f"{max(1, round(count / 1000))} KB")


def change(path: Path, size: str = "", to: str = "", turn: int = 0, strip: bool = False, folder: Path | None = None) -> tuple[Path, str]:
    """(the new picture, what it is and was). ValueError, in words, where it cannot be done."""
    from PIL import Image, ImageOps

    how, n = size_of(size)
    if turn % 360 not in (0, 90, 180, 270):
        raise ValueError("turn by 90, 180 or 270")
    turn %= 360
    was = path.suffix.lower().lstrip(".")
    kind = kind_of(to) or _ALSO.get(was, was)
    if not (how or to or turn or strip):
        raise ValueError("what is to be done with it: size, to, turn or strip?")
    img = _open(path)
    if kind not in _SAVES:  # its name says nothing: what it really is
        kind = next((k for k, v in _SAVES.items() if v == {"MPO": "JPEG"}.get(img.format, img.format)),
                    "jpg" if img.format in ("HEIF", "AVIF") and img.mode[-1] != "A" else "png")
    held = img.getexif().get(_ORIENTATION, 1)
    held = held if held in range(2, 9) else 1
    hidden, before = _hidden(img, strip), img.size if held < 5 else img.size[::-1]
    same = img.format in ("JPEG", "MPO") and kind == "jpg" and not turn and not how
    if same and held == 1 and not strip:
        raise ValueError(f"{path.name} is a JPG already")
    if same and strip:
        data, now = _bare_jpeg(path.read_bytes(), held), before  # only what is hidden goes: the picture itself stays point for point
    else:
        new = _plain(ImageOps.exif_transpose(img))
        if turn:
            new = new.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[turn])
        if how == "bytes":
            data, now = _under(new, kind, hidden, n, path.name)
        else:
            new = _fit(new, how, n)
            data, now = _packed(new, kind, hidden, 88 if how else 95), new.size
    done = "작게" if how else "돌림" if turn else "위치 지움" if strip else ""
    stem = f"{path.stem} ({done})" if done else path.stem
    new_path = _free(folder or path.parent, stem, path.suffix if _ALSO.get(was, was) == kind else "." + kind)
    tmp = new_path.with_name(f"~{new_path.stem}.triple")
    try:
        tmp.write_bytes(data)
        tmp.replace(new_path)  # whole or not at all
    finally:
        tmp.unlink(missing_ok=True)
    return new_path, f"{_told(now, len(data))}; was {_told(before, path.stat().st_size)}"


def those_in(folder: Path) -> list[Path]:
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in PICTURES | _PHONE and not p.name.startswith((".", "~"))), key=lambda p: p.name.casefold())


_NAME = r"(?P<a>\S.{0,79}?\.(?:jpe?g|jfif|png|webp|gif|bmp|tiff?|heic|heif|avif))"
_DO = r"(?:\s?(?:줘요?|주세요|주라|봐|놔))?"
_SIZE = r"(?P<size>절반|반|(?:가로|세로|너비|높이|긴\s?변)?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|퍼센트|프로|픽셀|px|mb|kb|메가(?:바이트)?|킬로(?:바이트)?)?)"
_SAID = tuple(re.compile(rf"^{_NAME}\s?(?:을|를|은|는)?\s*{rest}{_DO}$", re.I) for rest in (
    rf"(?:(?:용량|크기|사이즈)(?:를|을)?\s*)?(?:{_SIZE}\s?(?:으로|로|이하로|까지|안으로|밑으로)?\s*)?(?P<small>줄여|축소해|작게\s*(?:해|만들어|줄여))",
    r"(?P<to>jpe?g|png|webp|gif|bmp|tiff?|pdf|제이피지|피엔지|피디에프)\s?(?:으로|로|파일로|형식으로)\s*(?:바꿔|변환해|만들어|저장해|내보내)",
    r"(?P<turn>오른쪽|왼쪽|시계\s?방향|반시계\s?방향|거꾸로|180도|90도)\s?(?:으로|로)?\s*(?:돌려|회전해|회전시켜)",
    r"(?:에서\s*)?(?P<strip>(?:위치|촬영|숨은|메타|gps)\s?(?:정보|데이터)?(?:를|을)?\s*(?:지워|없애|빼|삭제해|제거해))",
))


def asked(said: str) -> dict | None:
    """{"files", "size", "to", "turn", "strip"} in "여행.jpg 절반으로 줄여줘"; None for anything else."""
    said = " ".join(said.split()).strip(".!~ ")
    for pattern in _SAID:
        hit = pattern.match(said)
        if hit is None:
            continue
        got = hit.groupdict()
        size = re.sub(r"\s", "", got.get("size") or "") or ("small" if got.get("small") else "")
        try:
            size_of(size)
        except ValueError:
            return None
        turn = {"왼쪽": 270, "반시계방향": 270, "거꾸로": 180, "180도": 180}.get(re.sub(r"\s", "", got.get("turn") or ""), 90) if got.get("turn") else 0
        return {"files": [got["a"]], "size": size, "to": (got.get("to") or "").lower(), "turn": turn, "strip": bool(got.get("strip"))}
    return None
