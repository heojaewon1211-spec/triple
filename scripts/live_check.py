"""1단계 라이브 점검: Triple의 화면/입력/안전 장치를 실제 Windows에서 확인한다.

Claude도 API 키도 쓰지 않는다. 모든 클릭과 입력은 이 스크립트가 띄운 테스트 창 안에서만 일어난다.

    .\\.venv\\Scripts\\python scripts\\live_check.py coords            # 클릭 좌표 (주 모니터)
    .\\.venv\\Scripts\\python scripts\\live_check.py coords --monitor 2
    .\\.venv\\Scripts\\python scripts\\live_check.py korean            # 한글 입력
    .\\.venv\\Scripts\\python scripts\\live_check.py stop              # Esc 두 번 중지
    .\\.venv\\Scripts\\python scripts\\live_check.py pause             # 사용자 입력 시 일시정지
    .\\.venv\\Scripts\\python scripts\\live_check.py confirm           # 확인 창 취소/바로/시간 초과
    .\\.venv\\Scripts\\python scripts\\live_check.py gate              # 위험 키 판정 + 확인 창(드라이런)
    .\\.venv\\Scripts\\python scripts\\live_check.py all

각 점검은 PASS/FAIL 줄을 출력한다. 실패해도 고치지 말고 출력 전체를 공유할 것.
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from triple.actions import ActionError, Executor  # noqa: E402
from triple.guard import Guard  # noqa: E402
from triple.safety import SafetyGate, Verdict  # noqa: E402
from triple.screen import Screen, enable_dpi_awareness  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def report(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{'  - ' + detail if detail else ''}", flush=True)


def dpi_percent() -> str:
    if sys.platform != "win32":
        return "n/a"
    import ctypes

    try:
        return f"{round(ctypes.windll.user32.GetDpiForSystem() / 96 * 100)}%"
    except (AttributeError, OSError):
        return "unknown"


# coords ------------------------------------------------------------------------------
def check_coords(monitor: int) -> None:
    """Draw targets at known screen pixels, click them through Executor using screenshot
    coordinates, and check (1) where the click landed and (2) that the screenshot shows the
    target at the same screenshot coordinates."""
    import tkinter as tk

    enable_dpi_awareness()
    geo = Screen(monitor_index=monitor).geometry
    print(f"[coords] monitor {monitor}: {geo.width}x{geo.height} at ({geo.left},{geo.top}), "
          f"scale {geo.scale:.3f}, system DPI {dpi_percent()}")
    fx = [0.12, 0.88, 0.5, 0.12, 0.88]
    fy = [0.12, 0.12, 0.5, 0.88, 0.88]
    targets = [(geo.left + round(geo.width * a), geo.top + round(geo.height * b)) for a, b in zip(fx, fy)]

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry(f"{geo.width}x{geo.height}+{geo.left}+{geo.top}")
    canvas = tk.Canvas(root, bg="white", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    r = 16
    for sx, sy in targets:
        lx, ly = sx - geo.left, sy - geo.top
        canvas.create_oval(lx - r, ly - r, lx + r, ly + r, fill="#ff0000", outline="")
    clicks: queue.Queue = queue.Queue()
    canvas.bind("<Button-1>", lambda e: clicks.put((e.x_root, e.y_root)))
    tolerance = max(2, round(1 / geo.scale) + 1)

    def work():
        time.sleep(0.8)
        screen = Screen(monitor_index=monitor)  # mss objects stay in the thread that made them
        shot = screen.screenshot()
        ex = Executor(screen.geometry)
        for i, (sx, sy) in enumerate(targets, 1):
            px, py = geo.to_shot(sx, sy)
            rgb = shot.getpixel((min(px, shot.width - 1), min(py, shot.height - 1)))
            seen = rgb[0] > 180 and rgb[1] < 90 and rgb[2] < 90
            report(f"coords m{monitor} #{i} screenshot shows target at ({px},{py})", seen, f"pixel {rgb}")
            ex.run("left_click", {"coordinate": [px, py]})
            try:
                cx, cy = clicks.get(timeout=2)
            except queue.Empty:
                report(f"coords m{monitor} #{i} click", False, "click never reached the test window")
                continue
            err = max(abs(cx - sx), abs(cy - sy))
            report(f"coords m{monitor} #{i} click landed", err <= tolerance,
                   f"target ({sx},{sy}) got ({cx},{cy}), error {err}px, tolerance {tolerance}px")
        root.after(0, root.destroy)

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()


# korean ------------------------------------------------------------------------------
def check_korean() -> None:
    import tkinter as tk

    samples = ["안녕 트리플", "한글 테스트 123 ABC", "ㄱㄴㄷ 가나다 !?"]
    print("[korean] 테스트 창에 Executor.type으로 입력합니다. 한/영 상태 그대로 두세요 (현재 IME 상태도 결과에 영향).")
    root = tk.Tk()
    root.title("Triple korean check")
    root.attributes("-topmost", True)
    root.geometry("600x80+200+200")
    entry = tk.Entry(root, font=("Malgun Gothic", 16))
    entry.pack(fill="both", expand=True, padx=10, pady=10)
    got: queue.Queue = queue.Queue()

    def read_and_clear():
        got.put(entry.get())
        entry.delete(0, "end")

    def work():
        ex = Executor(Screen().geometry)
        time.sleep(0.8)
        for text in samples:
            root.after(0, lambda: (root.focus_force(), entry.focus_set()))
            time.sleep(0.4)
            ex.run("type", {"text": text})
            time.sleep(0.4)
            root.after(0, read_and_clear)
            typed = got.get(timeout=3)
            report(f"korean type {text!r}", typed == text, f"got {typed!r}")
        root.after(0, root.destroy)

    threading.Thread(target=work, daemon=True).start()
    root.mainloop()


# stop --------------------------------------------------------------------------------
class TimedGuard(Guard):
    stop_at: float | None = None

    def request_stop(self) -> None:
        if self.stop_at is None:
            self.stop_at = time.monotonic()
        super().request_stop()


def check_stop() -> None:
    guard = TimedGuard()
    guard.start()
    ex = Executor(Screen().geometry, on_inject=guard.mark_injected, should_stop=lambda: guard.stopped)
    print("[stop] 20초짜리 wait를 실행합니다. 지금 Esc를 1초 안에 두 번 누르세요.")
    try:
        try:
            ex.run("wait", {"duration": 20})
            report("Esc Esc stops a running action", False, "wait finished without a stop")
            return
        except ActionError:
            ended = time.monotonic()
        latency = ended - (guard.stop_at or ended)
        report("Esc Esc stops a running action", latency < 0.3, f"stopped {latency * 1000:.0f} ms after the 2nd Esc")
        guard.reset()
        print("[stop] 이번엔 Esc를 2초 간격으로 천천히 두 번 누르세요 (멈추면 안 됨, 6초 대기).")
        time.sleep(6)
        report("slow Esc presses do not stop", not guard.stopped)
    finally:
        guard.close()


# pause -------------------------------------------------------------------------------
def check_pause() -> None:
    guard = Guard()
    guard.start()
    print("[pause] 2초 뒤 시작합니다. 시작 후 마우스를 1초 정도 움직였다가 손을 떼세요 (15초 동안 측정).")
    time.sleep(2)
    try:
        paused_at = resumed_at = None
        end = time.monotonic() + 15
        while time.monotonic() < end and resumed_at is None:
            def on_pause():
                nonlocal paused_at
                paused_at = time.monotonic()
                print("[pause] 일시정지 감지 - 손을 떼세요", flush=True)

            guard.wait_while_user_active(on_pause=on_pause)
            if paused_at is not None:
                resumed_at = time.monotonic()
            time.sleep(0.05)
        if paused_at is None:
            report("user input pauses the agent", False, "no user input was detected")
            return
        report("user input pauses the agent", True)
        idle = resumed_at - guard._last_user_input
        report("resumes about 2 s after the last input", 1.9 <= idle <= 2.4, f"resumed {idle:.2f} s after the last input")
        ex = Executor(Screen().geometry, on_inject=guard.mark_injected)
        ex.run("mouse_move", {"coordinate": [50, 50]})
        time.sleep(0.2)
        report("Triple's own input does not pause", not guard.user_active())
    finally:
        guard.close()


# confirm -----------------------------------------------------------------------------
def check_confirm() -> None:
    from triple.overlay import Overlay

    geo = Screen().geometry
    ov = Overlay(geo.left, geo.top, geo.width, geo.height)
    ov.start()
    cases = [
        ("Cancel 을 누르세요", False, False),
        ("Now 를 누르세요", False, True),
        ("아무것도 누르지 마세요 (시간 초과 = 취소)", False, False),
        ("아무것도 누르지 마세요 (시간 초과 = 진행 설정)", True, True),
    ]
    try:
        for message, proceed, expected in cases:
            print(f"[confirm] {message}")
            started = time.monotonic()
            ok = ov.confirm(message, 4.0, proceed)
            took = time.monotonic() - started
            report(f"confirm: {message}", ok == expected, f"returned {ok} after {took:.1f} s")
    finally:
        ov.close()


# gate --------------------------------------------------------------------------------
GATE_CASES = [
    ("alt+F4", Verdict.CONFIRM), ("ctrl+w", Verdict.CONFIRM), ("ctrl+q", Verdict.CONFIRM),
    ("super+r", Verdict.CONFIRM), ("shift+Delete", Verdict.CONFIRM), ("super+x", Verdict.CONFIRM),
    ("super+l", Verdict.BLOCK), ("ctrl+alt+Delete", Verdict.BLOCK), ("ctrl+shift+Escape", Verdict.BLOCK),
    # Spellings the executor also accepts (xdotool style).
    ("Super_L+l", Verdict.BLOCK), ("Super_L+r", Verdict.CONFIRM), ("Control_L+w", Verdict.CONFIRM),
    ("Alt_L+F4", Verdict.CONFIRM), ("win+l", Verdict.BLOCK),
]


def check_gate() -> None:
    from triple.config import Config
    from triple.direct import DirectTools

    gate = SafetyGate()
    print("[gate] 판정만 확인 (키는 보내지 않음)")
    for combo, expected in GATE_CASES:
        got = gate.check("key", {"text": combo}).verdict
        report(f"gate {combo!r}", got is expected, f"expected {expected.value}, got {got.value}")
    print("[gate] 드라이런으로 alt+F4를 눌러봅니다: 확인 창이 떠야 하고, 키는 절대 보내지지 않습니다. Cancel 을 누르세요.")
    tools = DirectTools(Config(live=False))
    try:
        answer = tools.press_key("alt+F4")
        report("alt+F4 shows the confirmation pill, Cancel declines", "declined" in answer, answer[:80])
    finally:
        tools.close()


CHECKS = {
    "coords": lambda a: check_coords(a.monitor),
    "korean": lambda a: check_korean(),
    "stop": lambda a: check_stop(),
    "pause": lambda a: check_pause(),
    "confirm": lambda a: check_confirm(),
    "gate": lambda a: check_gate(),
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("check", choices=[*CHECKS, "all"])
    p.add_argument("--monitor", type=int, default=1)
    args = p.parse_args()
    for name in (CHECKS if args.check == "all" else [args.check]):
        try:
            CHECKS[name](args)
        except Exception as exc:  # noqa: BLE001 - report and keep going
            report(f"{name} crashed", False, f"{type(exc).__name__}: {exc}")
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
