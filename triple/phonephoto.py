"""Reads one HEIC or AVIF photo in a process of its own (2.10.1): `python -I phonephoto.py <photo> <where its packages are>...`

What reads HEIC is C++ and dies of some damaged files. Here only this little process dies, and Triple says that the photo is damaged.
Told on stdout: one line of JSON (how large, of what kind, the camera's notes, the colour profile), then the points as they are. It imports nothing of Triple.
"""
import base64
import json
import sys
import warnings

NOT_THERE = 3  # the exit code when what reads this kind is not installed


def main(path: str, places: list[str]) -> int:
    sys.path += [p for p in places if p not in sys.path]
    warnings.simplefilter("ignore")
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetErrorMode(3)  # when it dies, it does so at once: no window, no report to Microsoft
    from PIL import Image, ImageOps, features

    with open(path, "rb") as file:
        avif = file.read(12)[8:11] == b"avi"
    if avif and not features.check("avif"):
        return NOT_THERE
    if not avif:
        try:
            import pi_heif

            pi_heif.register_heif_opener()
        except (ImportError, OSError):
            return NOT_THERE
    with Image.open(path) as img:
        told = {"format": img.format, "frames": getattr(img, "n_frames", 1)}
        if told["frames"] == 1:
            img.load()
            up = ImageOps.exif_transpose(img)
            if up.mode not in ("L", "LA", "RGB", "RGBA"):
                up = up.convert("RGBA" if up.mode[-1] in "Aa" else "RGB")
            told |= {"mode": up.mode, "size": up.size} | {k: base64.b64encode(up.info.get(k) or b"").decode() for k in ("exif", "icc_profile")}
    sys.stdout.buffer.write(json.dumps(told).encode() + b"\n")
    if told["frames"] == 1:
        sys.stdout.buffer.write(up.tobytes())
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
