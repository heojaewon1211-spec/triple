"""Are the photos of phones read by the Triple that is installed here, and does it live through damaged ones? For CI.

    python -I scripts\\photo_check.py [--told file]

With pythonw (no console, as Triple's window runs) what it says is only in the file."""
import collections
import importlib.util
import random
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from triple import pictures

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("phone_photos", HERE / "tests" / "phone_photos.py")
photos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(photos)
told: list[str] = []


def check() -> bool:
    fine = True
    with tempfile.TemporaryDirectory() as folder:
        at = Path(folder) / "휴대폰 사진"
        at.mkdir()
        photo = at / "IMG 0001.heic"
        photo.write_bytes(photos.PHONE)
        t = time.perf_counter()
        new, said = pictures.change(photo, to="jpg")
        took = time.perf_counter() - t
        with Image.open(new) as img:
            r, g, b = img.getpixel((44, 32))
            ok = img.size == (48, 64) and img.format == "JPEG" and r > 200 > 60 > b and pictures.where_taken(new)
        bare, _ = pictures.change(photo, strip=True)
        ok = ok and not pictures.where_taken(bare)
        told.append(f"{'OK  ' if ok else 'FAIL'} a HEIC becomes a JPG, upright, and without its place when wanted: {said}, {took:.2f} s")
        fine &= ok

        codes: list[int] = []
        real = subprocess.run

        def noted(*args, **more):
            done = real(*args, **more)
            codes.append(done.returncode)
            return done
        pictures.subprocess = type("noted", (), {**vars(subprocess), "run": staticmethod(noted)})

        def damaged(n: int) -> str:
            chance, data = random.Random(n), bytearray(photos.PHONE)
            if n == 1:
                data = photos.DEADLY
            elif n % 3 == 0:
                data = data[:chance.randrange(12, len(data))]
            else:
                for _ in range(chance.randrange(1, 8)):
                    data[chance.randrange(12, len(data))] = chance.randrange(256)
            one = at / f"{n}.heic"
            one.write_bytes(data)
            try:
                pictures.change(one, to="png")
                return "read all the same"
            except ValueError:
                return "said to be damaged"
        t = time.perf_counter()
        with ThreadPoolExecutor(4) as many:
            got = collections.Counter(many.map(damaged, range(120)))
        died = sum(code not in (0, 1) for code in codes)
        ok = sum(got.values()) == 120 and got["said to be damaged"] > 20
        told.append(f"{'OK  ' if ok else 'FAIL'} 120 damaged ones: {dict(got)}; what reads them died {died} times, Triple not once; {time.perf_counter() - t:.0f} s")
        return fine and ok


if __name__ == "__main__":
    try:
        well = check()
    except Exception:
        well = False
        told.append("FAIL " + traceback.format_exc())
    if "--told" in sys.argv:
        Path(sys.argv[sys.argv.index("--told") + 1]).write_text("\n".join(told) + "\n", encoding="utf-8")
    if sys.stdout:
        print("\n".join(told).encode("ascii", "backslashreplace").decode(), flush=True)
    sys.exit(0 if well else 1)
