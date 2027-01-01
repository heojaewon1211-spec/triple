"""Screen capture and the mapping between screenshot pixels and real screen pixels."""

from __future__ import annotations

import base64
import ctypes
import io
import sys
import time
from dataclasses import dataclass

from PIL import Image


def enable_dpi_awareness() -> None:
    """Make Windows report physical pixels so clicks land where Claude sees them."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor aware
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


@dataclass(frozen=True)
class Geometry:
    """Primary monitor geometry and the scale applied to screenshots."""

    left: int
    top: int
    width: int
    height: int
    scale: float  # screenshot pixels = screen pixels * scale

    @property
    def shot_size(self) -> tuple[int, int]:
        return round(self.width * self.scale), round(self.height * self.scale)

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """Screenshot coordinates -> absolute screen coordinates, clamped to the monitor."""
        sx = self.left + round(x / self.scale)
        sy = self.top + round(y / self.scale)
        sx = min(max(sx, self.left), self.left + self.width - 1)
        sy = min(max(sy, self.top), self.top + self.height - 1)
        return sx, sy

    def to_shot(self, sx: float, sy: float) -> tuple[int, int]:
        """Absolute screen coordinates -> screenshot coordinates."""
        return round((sx - self.left) * self.scale), round((sy - self.top) * self.scale)


def open_mss():
    """mss's screen grabber: mss.MSS on new releases (mss.mss is deprecated there and will go), mss.mss before."""
    import mss

    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


# What Claude 4.7 and later models see without resizing: a long edge up to 2576 px and at most 4784
# visual tokens (a token per 28x28 tile). Beyond either, the API shrinks the picture silently and Claude's
# coordinates no longer match Triple's pixels.
MAX_EDGE, MAX_TOKENS, TILE = 2576, 4784, 28


def compute_scale(width: int, height: int, long_edge: int) -> float:
    """The scale for screenshots: within the configured long edge and Claude's own limits."""
    import math

    scale = min(1.0, min(long_edge, MAX_EDGE) / max(width, height))
    while math.ceil(width * scale / TILE) * math.ceil(height * scale / TILE) > MAX_TOKENS:
        scale *= 0.99
    return scale


class NoPicture(RuntimeError):
    """Windows gives no picture of the screen now."""


def _layout() -> tuple | None:
    """Changes when a monitor is plugged in or out or its size changes. A few microseconds."""
    if sys.platform != "win32":
        return None
    metric = ctypes.windll.user32.GetSystemMetrics
    return tuple(metric(n) for n in (0, 1, 76, 77, 78, 79, 80))


def _is_locked() -> bool:
    """The lock screen or an administrator's question (UAC) is up: no program sees or touches the screen then."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.WinDLL("user32")
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    user32.CloseDesktop.argtypes = [ctypes.c_void_p]
    desktop = user32.OpenInputDesktop(0, False, 0x0001)
    if desktop:
        user32.CloseDesktop(desktop)
    return not desktop


class Screen:
    def __init__(self, long_edge: int = 1920, monitor_index: int = 1) -> None:
        enable_dpi_awareness()
        self._seen_layout = _layout()
        self._mss = open_mss()
        count = len(self._mss.monitors) - 1  # index 0 is the union of all displays
        if count < 1:
            raise NoPicture("this PC has no display now")
        if not 1 <= monitor_index <= count:  # unplugged since it was chosen: better the main one than nothing at all
            print(f"[triple] monitor {monitor_index} is not there (this PC has {count}): using 1", file=sys.stderr, flush=True)
            monitor_index = 1
        self.index = monitor_index
        mon = self._mss.monitors[monitor_index]
        self.monitor = mon
        self.geometry = Geometry(
            left=mon["left"],
            top=mon["top"],
            width=mon["width"],
            height=mon["height"],
            scale=compute_scale(mon["width"], mon["height"], long_edge),
        )

    def close(self) -> None:
        """Release the capture handles (on Windows each Screen holds device contexts and a bitmap)."""
        m, self._mss = getattr(self, "_mss", None), None
        if m is not None:
            m.close()

    @property
    def changed(self) -> bool:
        """The monitors are not as they were when this was made."""
        return _layout() != self._seen_layout

    def _grab(self, box: dict) -> Image.Image:
        raw = self._grab_raw(box)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def _grab_raw(self, box: dict):
        try:
            return self._mss.grab(box)
        except Exception:  # noqa: BLE001 - after sleep, the lock screen or another display its handles are worth nothing
            self.close()
            self._mss = open_mss()
            try:
                return self._mss.grab(box)
            except Exception as exc:
                raise NoPicture("Windows is locked, or it asks for an administrator's OK (UAC): no program can see the screen "
                                "until the user is done with that. Tell the user." if _is_locked() else
                                f"Windows gives no picture of the screen ({exc}). Tell the user.") from exc

    def small(self, by: int, frame=None) -> Image.Image:
        """The screen in grey, `by` times smaller; at 1920 x 1080 it takes an eighth of the work of making the whole
        picture first. (Red and blue are exchanged in it: good for comparing, not for looking at.)"""
        raw = frame or self._grab_raw(self.monitor)
        return Image.frombuffer("RGBX", tuple(raw.size), raw.raw, "raw", "RGBX", 0, 1).reduce(by).convert("L")

    def signature(self, frame=None) -> bytes:
        """A tiny, coarse picture of the screen: equal while nothing visible changes (a blinking caret or a
        tick of the clock barely moves it), different when a page, menu or window changes."""
        small = self.small(8, frame).resize((48, 27), Image.BOX)
        return bytes(v // 24 for v in small.tobytes())

    def frame(self):
        """The screen as Windows hands it over, for `signature`, `screenshot` and `changed`: to take it is most of the work (10 to 30 ms)."""
        return self._grab_raw(self.monitor)

    def screenshot(self, frame=None) -> Image.Image:
        raw = frame or self._grab_raw(self.monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        size = self.geometry.shot_size
        if img.size != size:
            img = img.resize(size, Image.LANCZOS)
        return img

    def what_changed(self, before, after):
        """changed_region of two frames, in the points of a screenshot."""
        if before.size == after.size and before.raw == after.raw:
            return "none"
        a, b = (Image.frombuffer("RGBX", tuple(f.size), f.raw, "raw", "RGBX", 0, 1) for f in (before, after))
        return changed_region(a, b, shown=self.geometry.shot_size)

    def zoom(self, region: list[float]) -> Image.Image:
        """Capture a region (in screenshot coordinates) at full resolution."""
        x0, y0, x1, y1 = region
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        sx0, sy0 = self.geometry.to_screen(x0, y0)
        sx1, sy1 = self.geometry.to_screen(x1, y1)
        box = {"left": sx0, "top": sy0, "width": max(1, sx1 - sx0), "height": max(1, sy1 - sy0)}
        img = self._grab(box)
        # Fit inside the usual screenshot size, keeping the aspect ratio.
        max_w, max_h = self.geometry.shot_size
        ratio = min(max_w / img.width, max_h / img.height)
        if ratio < 1 or ratio > 1.01:
            img = img.resize((max(1, round(img.width * ratio)), max(1, round(img.height * ratio))), Image.LANCZOS)
        return img


def list_monitors() -> list[dict]:
    enable_dpi_awareness()
    with open_mss() as m:
        return [dict(mon) for mon in m.monitors[1:]]


def encode_png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def image_block(img: Image.Image) -> dict:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": encode_png(img)},
    }


def settle(grab, now=time.monotonic, sleep=time.sleep, min_ms: int = 60, quiet_ms: int = 200,
           max_ms: int = 2000, step_ms: int = 40, still_ms: int = 0, still=None) -> tuple[bool, float]:
    """Watch the screen until it stops changing (quiet for quiet_ms), at most max_ms. Like a live view:
    a page that is still loading is waited for, a still screen is read at once. Returns (changed, seconds).
    still_ms: a screen that has not changed at all is given this long to begin. still: called (with: has it changed?) when it looks the
    same a second time, while the rest of quiet_ms is waited for; again after another change."""
    start = now()
    last, changed, told = grab(), False, False
    quiet_since = start
    sleep(min_ms / 1000)
    while True:
        current = grab()
        t = now()
        if current != last:
            last, changed, quiet_since, told = current, True, t, False
        elif t - quiet_since >= quiet_ms / 1000 and t - start >= (min_ms if changed else max(min_ms, still_ms)) / 1000:
            return changed, t - start
        elif still is not None and not told:
            told = True
            still(changed)
        if t - start >= max_ms / 1000:
            return changed, t - start
        sleep(step_ms / 1000)


def wait_for_change(grab, timeout: float, now=time.monotonic, sleep=time.sleep, step_ms: int = 100,
                    should_stop=lambda: False, **settle_kw) -> tuple[bool, float]:
    """Wait until the screen changes (a download ends, a reply arrives), then until it settles; or give up
    after `timeout` seconds. Returns (changed, seconds)."""
    start = now()
    first = grab()
    while now() - start < timeout and not should_stop():
        sleep(step_ms / 1000)
        if grab() != first:
            _, more = settle(grab, now=now, sleep=sleep, **settle_kw)
            return True, now() - start
    return False, now() - start


def changed_region(before: Image.Image, after: Image.Image, max_fraction: float = 0.3, margin: int = 24,
                   threshold: int = 40, min_pixels: int = 48, shown: tuple[int, int] | None = None):
    """What changed between two screenshots of the same size: "none", a box (x0, y0, x1, y1) with a margin
    when the change is small, or None when so much changed that the whole screen should be looked at.
    A blinking caret or a few stray pixels are not a change. `shown`: the size of the picture the box is meant for, when
    these are larger."""
    from PIL import ImageChops

    if before.size != after.size:
        return None
    diff = ImageChops.difference(before.convert("L"), after.convert("L")).point(lambda v: 255 if v > threshold else 0)
    changed = diff.histogram()[255]
    (full, tall), (w, h) = after.size, shown or after.size
    if changed < min_pixels * (full * tall) / (w * h):
        return "none"
    x0, y0, x1, y1 = diff.getbbox()
    if shown:
        x0, y0, x1, y1 = x0 * w // full, y0 * h // tall, -(-x1 * w // full), -(-y1 * h // tall)
    box = (max(0, x0 - margin), max(0, y0 - margin), min(w, x1 + margin), min(h, y1 + margin))
    if (box[2] - box[0]) * (box[3] - box[1]) > max_fraction * w * h:
        return None
    return box
