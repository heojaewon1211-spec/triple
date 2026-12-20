"""Play every overlay state once, so the design can be seen on a real screen. Nothing is clicked.

    .\\.venv\\Scripts\\python scripts\\overlay_demo.py

`--capture DIR` saves a PNG per state (Linux/X only: on Windows the overlay is excluded from screen
capture on purpose, so use the Snipping Tool there). Pixels in the overlay's see-through key colour are
replaced by `--backdrop IMAGE` so the shots look like they would on a desktop.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from triple.overlay import _KEY_COLOR, Overlay  # noqa: E402
from triple.screen import Screen  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--capture", type=Path)
    p.add_argument("--backdrop", type=Path)
    args = p.parse_args()

    geo = Screen().geometry
    ov = Overlay(geo.left, geo.top, geo.width, geo.height)
    ov.start()
    cx, cy = geo.left + geo.width // 2, geo.top + geo.height // 2

    def shot(name: str, wait: float = 0.6) -> None:
        time.sleep(wait)
        if not args.capture:
            time.sleep(1.2)
            return
        from PIL import Image

        args.capture.mkdir(parents=True, exist_ok=True)
        img = Screen().screenshot().convert("RGB")
        if args.backdrop:
            from PIL import ImageChops

            key = tuple(int(_KEY_COLOR[i:i + 2], 16) for i in (1, 3, 5))
            back = Image.open(args.backdrop).convert("RGB").resize(img.size)
            ours = ImageChops.difference(img, Image.new("RGB", img.size, key)).convert("L").point(
                lambda v: 255 if v > 8 else 0)
            img = Image.composite(img, back, ours)
        img.save(args.capture / f"{name}.png")
        print("saved", name, flush=True)

    ov.set_mode(False)
    ov.set_state("working")
    ov.status("메모장을 열고 '안녕 트리플' 입력")
    ov.mark(cx - 200, cy - 80, "dry run: left_click")
    shot("1-dry-run-click")
    ov.set_mode(True)
    ov.set_state("thinking")
    ov.status("화면을 보고 다음 동작을 고르는 중")
    shot("2-thinking", 0.4)
    ov.set_state("working")
    ov.status("검색창에 입력하는 중")
    ov.mark(cx + 120, cy + 40, "type")
    shot("3-live-type")
    ov.set_state("paused")
    ov.status("직접 조작 중 - 손을 떼면 2초 뒤 이어서 해요")
    shot("4-paused")
    ov.set_state("working")
    ov.annotate(cx - 260, cy + 160, "여기서 해상도를 바꿀 수 있어요")
    ov.status("설정 위치를 안내하는 중")
    shot("5-annotate")
    t = threading.Thread(target=lambda: ov.confirm("메일을 Dana에게 보내기", 4.0), daemon=True)
    t.start()
    shot("6-confirm", 1.2)
    t.join(5)
    ov.set_state("done")
    ov.status("메모장에 '안녕 트리플'을 입력했어요")
    shot("7-done")
    ov.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
