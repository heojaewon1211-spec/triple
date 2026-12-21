"""Is this PC ready for Triple, and how fast is it here? (`triple doctor --json`, `triple bench`)"""

from __future__ import annotations

import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass
class Check:
    id: str
    label: str
    run: Callable[[], str | None]  # returns a detail, raises when not ready
    fix: str
    optional: bool = False


def readiness(checks: list[Check]) -> dict:
    rows = []
    for c in checks:
        try:
            detail = c.run() or ""
            rows.append({"id": c.id, "label": c.label, "ok": True, "detail": detail, "fix": ""})
        except Exception as exc:  # noqa: BLE001 - each failure is reported, not raised
            rows.append({"id": c.id, "label": c.label, "ok": False, "optional": c.optional,
                         "detail": f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__, "fix": c.fix})
    needed = [r for r in rows if not r.get("optional")]
    return {"ready": all(r["ok"] for r in needed), "passed": sum(r["ok"] for r in rows), "total": len(rows),
            "checks": rows}


def default_checks(cfg) -> list[Check]:
    def python():
        if sys.version_info < (3, 10):
            raise RuntimeError(sys.version.split()[0])
        return sys.version.split()[0]

    def voice():
        import faster_whisper  # noqa: F401
        import sounddevice  # noqa: F401
        return "faster-whisper, sounddevice"

    def mic():
        import sounddevice

        inputs = [d for d in sounddevice.query_devices() if d.get("max_input_channels", 0) > 0]
        if not inputs:
            raise RuntimeError("no input device")
        return f"{len(inputs)} input device(s)"

    def claude():
        import shutil

        path = shutil.which("claude")
        if not path:
            raise RuntimeError("claude is not on PATH")
        return path

    def billing():
        from .claude_session import billing_risks

        risks = billing_risks(Path.home())
        if risks:
            raise RuntimeError("; ".join(risks))
        return "plan only"

    def screen():
        from .screen import Screen

        s = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)
        try:
            w, h = s.geometry.shot_size
            return f"{s.geometry.width}x{s.geometry.height} -> {w}x{h}"
        finally:
            s.close()

    def overlay():
        import tkinter  # noqa: F401
        return "tkinter"

    def uia():
        from .uia import make_uia

        if make_uia() is None:
            raise RuntimeError("UI Automation not available")
        return "uiautomation"

    return [
        Check("python", "Python 3.10+", python, "Install Python 3.10 or later from python.org."),
        Check("voice", "Voice packages", voice, 'In the Triple folder: .venv\\Scripts\\pip install -e ".[voice]"'),
        Check("mic", "Microphone", mic, "Plug in a microphone and allow desktop apps to use it in Windows "
              "Settings > Privacy > Microphone."),
        Check("claude", "Claude Code", claude, "Install Claude Code, run `claude` once and sign in with your Claude plan."),
        Check("billing", "Plan-only billing", billing, "Remove apiKeyHelper and API keys from ~/.claude/settings.json."),
        Check("screen", "Screen capture", screen, "Check the display; `triple doctor` lists the monitors."),
        Check("overlay", "Overlay (tkinter)", overlay, "Reinstall Python from python.org with Tcl/Tk."),
        Check("uia", "Accessibility (optional)", uia, '.venv\\Scripts\\pip install -e ".[windows]" (Windows only)',
              optional=True),
    ]


def bench(steps: dict[str, Callable[[], object]], repeat: int = 5) -> list[dict]:
    rows = []
    for name, fn in steps.items():
        times, error = [], ""
        for _ in range(repeat):
            start = time.perf_counter()
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 - report the step, keep timing the others
                error = f"{type(exc).__name__}: {exc}"
                break
            times.append((time.perf_counter() - start) * 1000)
        if error:
            rows.append({"step": name, "ok": False, "detail": error})
        else:
            rows.append({"step": name, "ok": True, "runs": len(times), "median_ms": round(statistics.median(times), 1),
                         "max_ms": round(max(times), 1)})
    return rows


def default_bench(cfg, with_claude: bool = False) -> dict[str, Callable[[], object]]:
    import array
    import io

    from .live import EnergyVAD
    from .screen import Screen

    screen = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)

    def capture_jpeg():
        buf = io.BytesIO()
        screen.screenshot().convert("RGB").save(buf, format="JPEG", quality=cfg.jpeg_quality)

    speechy = array.array("h", [3000 if i % 2 else -3000 for i in range(16000 * 2)]).tobytes()

    def vad_2s():
        vad = EnergyVAD()
        for i in range(0, len(speechy), 3200):
            vad.feed(speechy[i:i + 3200])

    steps: dict[str, Callable[[], object]] = {"screenshot + JPEG": capture_jpeg, "voice detector, 2 s of audio": vad_2s}
    try:
        from .hearing import Transcriber

        whisper = Transcriber(cfg.voice_model, cfg.voice_language)
        whisper.load()
        steps["Whisper, 2 s of audio"] = lambda: whisper.transcribe(speechy)
    except Exception:  # noqa: BLE001 - the voice extra is optional
        pass
    if with_claude:
        import shutil
        import subprocess

        from .claude_session import plan_only_env

        def claude_first_answer():
            exe = shutil.which("claude") or "claude"
            subprocess.run([exe, "-p", "--model", cfg.voice_claude_model, "--effort", cfg.voice_effort, "--tools", "",
                            "--strict-mcp-config", "한 단어로만 대답해: 안녕"], capture_output=True, timeout=120,
                           env=plan_only_env(dict(__import__("os").environ)), check=True)

        steps["Claude talker, one short answer (your plan)"] = claude_first_answer
    return steps
