"""`triple doctor --monitors`: does Triple point at the right place on every monitor of this PC?

Moves the pointer to five places on each monitor and asks Windows where it is; nothing is clicked."""

from __future__ import annotations


def check_monitors(mouse=None, make_screen=None, monitors=None, sleep=None) -> tuple[bool, list[str]]:
    if mouse is None:
        from pynput.mouse import Controller

        mouse = Controller()
    if make_screen is None:
        from .screen import Screen as make_screen
    if monitors is None:
        from .screen import list_monitors

        monitors = list_monitors()
    if sleep is None:
        import time

        sleep = time.sleep
    good, lines, before = True, [], tuple(mouse.position)
    try:
        for i, m in enumerate(monitors, 1):
            wrong = []
            screen = make_screen(monitor_index=i)
            try:
                g = screen.geometry
                size = screen.screenshot().size
                if size != g.shot_size:
                    wrong.append(f"picture {size[0]}x{size[1]}, expected {g.shot_size[0]}x{g.shot_size[1]}")
                w, h = g.shot_size
                for x, y in ((w // 2, h // 2), (20, 20), (w - 20, 20), (20, h - 20), (w - 20, h - 20)):
                    want = g.to_screen(x, y)
                    mouse.position = want
                    sleep(0.05)
                    at = tuple(mouse.position)
                    if max(abs(at[0] - want[0]), abs(at[1] - want[1])) > 2:
                        wrong.append(f"pointed at {want}, the pointer is at {at}")
            except Exception as exc:  # noqa: BLE001 - the other monitors are still worth a look
                wrong.append(f"{type(exc).__name__}: {exc}")
            finally:
                getattr(screen, "close", lambda: None)()
            good = good and not wrong
            place = f"{m['width']}x{m['height']} at ({m['left']},{m['top']})"
            lines.append(f"  {'FAIL' if wrong else 'ok  '} monitor {i} ({place})" + "".join(f"\n       {x}" for x in wrong))
    finally:
        mouse.position = before
    if len(monitors) < 2:
        lines.append("  only one monitor is connected")
    return good, lines
