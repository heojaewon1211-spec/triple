"""Command line: `triple run`, `triple daemon`, `triple mcp`, `triple doctor`."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

from . import __version__
from .config import Config, default_config_path, load_config, validate


def build_runtime(cfg: Config, teach: bool = False, interactive: bool = True):
    """Wire up screen, guard, executor, overlay and Claude client."""
    import anthropic

    from .actions import MOUSE_SPEEDS, Executor
    from .agent import Agent
    from .guard import Guard
    from .overlay import make_overlay
    from .screen import Screen

    screen = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)
    guard = Guard()
    guard.start()
    executor = Executor(screen.geometry, on_inject=guard.mark_injected, should_stop=lambda: guard.stopped,
                        move_seconds=MOUSE_SPEEDS[cfg.mouse_speed], should_yield=guard.user_active,
                        type_delay=cfg.type_delay_ms / 1000)
    g = screen.geometry
    overlay = make_overlay(cfg.overlay, g.left, g.top, g.width, g.height, interactive=interactive,
                           flight_seconds=MOUSE_SPEEDS[cfg.mouse_speed])
    from .uia import MaskedScreen, make_uia

    # The API agent sees the same masked pictures as Claude in the app: passwords and private mode.
    agent = Agent(cfg, anthropic.Anthropic(), MaskedScreen(screen, cfg, make_uia()), executor, overlay, guard,
                  teach=teach)
    return agent, guard, overlay


def _cfg_from_args(args) -> Config:
    cfg = load_config(Path(args.config) if args.config else None)
    cfg = cfg.with_overrides(
        model=args.model,
        effort=args.effort,
        max_steps=args.max_steps,
        monitor=args.monitor,
        live=True if args.live else None,
        overlay=False if args.no_overlay else None,
        speak=True if getattr(args, "speak", False) or getattr(args, "voice", False) else None,
        voice=True if getattr(args, "voice", False) else None,
    )
    if getattr(args, "fastest", False):
        from .config import fastest

        cfg = fastest(cfg)
    validate(cfg)
    return cfg


def _print_result(res) -> int:
    print(f"\n[{res.status}] {res.summary}")
    print(f"steps: {res.steps}, actions: {len(res.actions)}")
    return 0 if res.status == "done" else 1


def cmd_run(args) -> int:
    cfg = _cfg_from_args(args)
    agent, guard, overlay = build_runtime(cfg, teach=args.teach)
    try:
        return _print_result(agent.run(args.task))
    except KeyboardInterrupt:
        print("\n[stopped]")
        return 130
    finally:
        overlay.close()
        guard.close()


def cmd_daemon(args) -> int:
    from pynput import keyboard

    cfg = _cfg_from_args(args)
    agent, guard, overlay = build_runtime(cfg, teach=args.teach)
    busy = threading.Lock()

    def launch():
        if not busy.acquire(blocking=False):
            guard.request_stop()  # the hotkey again stops the running task
            return

        def work():
            try:
                task = overlay.ask_task()
                if task:
                    _print_result(agent.run(task))
            except Exception as exc:  # noqa: BLE001 - keep the daemon alive
                overlay.status(f"error: {exc}")
            finally:
                busy.release()

        threading.Thread(target=work, daemon=True).start()

    mode = "live" if cfg.live else "dry run"
    print(f"[triple] {mode}. Press {cfg.hotkey} to give a task, Esc twice to stop, Ctrl+C here to quit.")
    with keyboard.GlobalHotKeys({cfg.hotkey: launch}) as hk:
        try:
            hk.join()
        except KeyboardInterrupt:
            pass
    overlay.close()
    guard.close()
    return 0


def cmd_mcp(args) -> int:
    if args.app:
        os.environ["TRIPLE_APP"] = "1"  # the overlay shows its bar only while the window's chat is at work
    if args.helper:
        os.environ["TRIPLE_HELPER"] = str(args.helper)
    from .mcp_server import serve

    serve(_cfg_from_args(args), task_tools=not args.no_task_tools, own_mode=args.own_mode)
    return 0


def _voice_cfg(args) -> Config:
    cfg = _cfg_from_args(args)
    if getattr(args, "single", False):
        cfg = cfg.with_overrides(voice_duplex=False)
    if getattr(args, "push_to_talk", False):
        cfg = cfg.with_overrides(voice_always=False)
    elif getattr(args, "always", False):
        cfg = cfg.with_overrides(voice_always=True)
    return cfg


def cmd_voice(args) -> int:
    import os
    import tempfile

    cfg = _voice_cfg(args)
    try:
        import faster_whisper  # noqa: F401
        import sounddevice  # noqa: F401
    except ImportError:
        print('[triple] voice needs the voice extra: .\\.venv\\Scripts\\pip install -e ".[voice]"', file=sys.stderr)
        return 2
    from .claude_session import ClaudeSession, billing_risks, claude_command, find_claude, write_mcp_config

    claude = find_claude()
    if not claude:
        print("[triple] Claude Code is not installed or not on PATH. Install it, run `claude` once and sign in "
              "with your Claude plan.", file=sys.stderr)
        return 2

    risks = billing_risks(Path.home())
    if risks:
        print("[triple] Not starting: these Claude Code settings could bill an API key instead of your "
              "Claude plan. Remove them, or run Claude Code without them:", file=sys.stderr)
        for risk in risks:
            print(f"  - {risk}", file=sys.stderr)
        return 2
    from .guard import Guard
    from .hearing import HoldHotkey, Recorder, make_transcriber
    from .live import make_live_listener
    from .overlay import make_overlay
    from .screen import Screen
    from .speech import SpeechQueue, make_speaker
    from .voice import VOICE_PROMPT, VoiceLoop

    work = os.path.join(tempfile.gettempdir(), "triple-voice")
    os.makedirs(work, exist_ok=True)
    # The MCP server gets the same config file and display as this process.
    extra = (["--config", str(Path(args.config).resolve())] if args.config else []) + ["--monitor", str(cfg.monitor)]
    extra += ["--no-overlay"] if not cfg.overlay else []
    extra += ["--fastest"] if getattr(args, "fastest", False) else []
    mcp = write_mcp_config(os.path.join(work, "mcp.json"), live=cfg.live, speak=False, extra_args=extra)
    extra_text = f"\n{cfg.extra_instructions}\n" if cfg.extra_instructions else ""

    def prompt_file(name: str, text: str) -> str:
        path = os.path.join(work, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text + extra_text)
        return path

    from .duplex import TALKER_PROMPT, WORKER_PROMPT, Conductor

    from .duplex import worker_prompt

    from .assistant import for_claude
    from .memory import Memory
    from .runtime import default_mode_path

    remembered = "\n\n".join(x for x in (for_claude(), Memory().summary()) if x)
    remembered = f"\n\n{remembered}" if remembered else ""
    prompt = prompt_file("prompt.txt", (worker_prompt(cfg.live) if cfg.voice_duplex
                         else VOICE_PROMPT + ("\nMode: LIVE." if cfg.live else "\nMode: DRY RUN: nothing really runs."))
                         + remembered)
    worker_model = cfg.duplex_worker_model if cfg.voice_duplex else cfg.voice_claude_model
    worker_effort = cfg.duplex_worker_effort if cfg.voice_duplex else cfg.voice_effort
    # A private working folder: no project CLAUDE.md, hooks or settings, and no other conversation to resume.
    session = ClaudeSession(lambda resume_id: claude_command(mcp, resume_id, prompt, claude=claude,
                                                             model=worker_model, effort=worker_effort), cwd=work,
                            mode_path=default_mode_path())
    talker = None
    if cfg.voice_duplex:  # a second, tool-free session that only talks
        talk_prompt = prompt_file("talker.txt", TALKER_PROMPT + remembered)
        talk_dir = os.path.join(work, "talker")
        os.makedirs(talk_dir, exist_ok=True)
        talker = ClaudeSession(lambda resume_id: claude_command(None, resume_id, talk_prompt, claude=claude,
                                                                model=cfg.voice_claude_model,
                                                                effort=cfg.voice_effort), cwd=talk_dir)

    g = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor).geometry
    from .actions import MOUSE_SPEEDS

    overlay = make_overlay(cfg.overlay, g.left, g.top, g.width, g.height, interactive=False, pill_at="bottom",
                           flight_seconds=MOUSE_SPEEDS[cfg.mouse_speed])
    overlay.set_mode(cfg.live)
    guard = Guard()
    guard.start()
    speaker = make_speaker(cfg.voice_rate, cfg)
    if hasattr(speaker, "warm"):
        threading.Thread(target=speaker.warm, daemon=True).start()  # first word without start-up delay
    speech = SpeechQueue(speaker)
    transcriber = make_transcriber(cfg)
    recorder = Recorder(keep_open=True)  # open between presses: the first syllable is never cut
    loop = VoiceLoop(cfg, session, recorder, transcriber, speech, overlay, guard)
    # Live mode: the mic stays open; Triple's own speech raises the bar for barging in.
    loop.listener = make_live_listener(cfg, transcriber.transcribe, loop.on_live_start, loop.on_live_utterance,
                                       echo=lambda: not speech.idle())
    if cfg.live_partial_ms:
        from .live import Partials

        loop.listener.partials = Partials(transcriber.quick, loop.on_partial_text)
    from .fastears import make_fast_ears
    from .live import make_wake_gate

    loop.listener.fast = make_fast_ears(cfg, loop.on_quick_text, notify=overlay.status)

    loop.listener.gate = make_wake_gate(cfg, loop.uncalled_counts_now, loop._show_live_idle)
    # Instant commands ("스크롤 내려") run here through Triple's own tools and safety gate.
    from .actions import Executor
    from .direct import DirectTools, Runtime
    from .instant import make_instant_runner

    screen = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=cfg.monitor)
    executor = Executor(screen.geometry, on_inject=guard.mark_injected, should_stop=lambda: guard.stopped,
                        move_seconds=MOUSE_SPEEDS[cfg.mouse_speed], should_yield=guard.user_active,
                        type_delay=cfg.type_delay_ms / 1000)
    direct = DirectTools(cfg, lambda c: Runtime(screen, executor, overlay, guard), mode_file=default_mode_path())
    w, h = screen.geometry.shot_size
    direct.follow_monitors = False  # the overlay is this program's own
    loop.instant = make_instant_runner(direct, (w / 2, h / 2))

    def new_request() -> None:
        from .runtime import note_request

        try:
            note_request(default_mode_path())
        except (OSError, RuntimeError):
            pass

    loop.on_request = new_request
    from .instant import make_open_runner

    loop.preopen = make_open_runner(direct)
    from .ahead import Ahead
    from .hearing import hear_names

    loop.ahead = Ahead(loop.instant, lambda: cfg, on_done=loop.did_early)
    loop.ahead.on_names = lambda elements: hear_names(transcriber, elements)
    loop.ahead.on_ready = lambda after: loop.latency.early("ready", after)
    if cfg.voice_attach_screen:
        import io

        def screen_jpeg() -> bytes:
            # A fresh capture object per call: requests run on worker threads.
            buf = io.BytesIO()
            from .runtime import read_monitor

            shot = Screen(long_edge=cfg.screenshot_long_edge, monitor_index=read_monitor() or cfg.monitor)
            try:
                # The same masks as every other screenshot: private mode and password fields.
                img = direct._private(shot.screenshot(), shot.geometry)
                img.convert("RGB").save(buf, format="JPEG", quality=cfg.jpeg_quality)
            finally:
                shot.close()
            return buf.getvalue()

        loop.screen_jpeg = screen_jpeg
    if talker is not None:
        from types import SimpleNamespace

        loop.conductor = Conductor(talker, session, SimpleNamespace(say=loop._say, cut=speech.cut), overlay,
                                   screen_jpeg=loop.screen_jpeg, on_activity=loop.touch)
        loop.conductor.mark = loop.latency.mark
        loop.session = talker
    loop.watch_stop()
    hotkey = HoldHotkey(cfg.hotkey, loop.on_hotkey_down, loop.on_hotkey_up)
    live_key = HoldHotkey(cfg.live_hotkey, lambda: loop.set_live(not loop.live), lambda: None)
    type_key = HoldHotkey(cfg.type_hotkey, loop.type_request, lambda: None)

    threading.Thread(target=session.warm, daemon=True).start()  # Claude and the MCP server start meanwhile

    def open_mic():
        try:
            recorder.open()
        except Exception as exc:  # noqa: BLE001 - reported again when the key is pressed
            print(f"[triple] microphone: {exc}", file=sys.stderr)

    threading.Thread(target=open_mic, daemon=True).start()
    if talker is not None:
        threading.Thread(target=talker.warm, daemon=True).start()
    overlay.set_state("thinking")
    overlay.status("음성 인식 모델을 불러오는 중")
    from .hearing import load_with_notice

    def tell(message: str) -> None:
        overlay.status(message)
        print(f"[triple] {message}", file=sys.stderr, flush=True)

    load_with_notice(transcriber, tell)

    def tell_update() -> None:
        from .updates import update_notice

        notice = update_notice(cfg)
        if notice:
            print(f"[triple] {notice}", file=sys.stderr, flush=True)

    threading.Thread(target=tell_update, daemon=True).start()
    from .live import tune_partials

    tune_partials(loop.listener, transcriber, cfg)
    hotkey.start()
    live_key.start()
    type_key.start()
    keys = cfg.hotkey.replace("<", "").replace(">", "")
    live_keys = cfg.live_hotkey.replace("<", "").replace(">", "")
    if cfg.voice_always:
        loop.set_live(True)
    else:
        overlay.set_state("done")
        overlay.status(f"{keys} 를 누른 채로 말하세요 ({live_keys}: 라이브)")
    mode = "live" if cfg.live else "dry run"
    print(f"[triple] voice, {mode}, on your Claude plan (no API key). Hold {keys} and talk, or press "
          f"{live_keys} for hands-free live listening (say '트리플, ...'), "
          f"{cfg.type_hotkey.replace('<', '').replace('>', '')} to type instead; Esc twice stops; Ctrl+C here quits.")
    leave = threading.Event()
    tray = None
    if cfg.tray and sys.platform == "win32":
        from .tray import start_tray

        def run_check() -> None:
            import subprocess

            subprocess.Popen(["cmd", "/k", sys.executable, *(["-I"] if sys.flags.isolated else []), "-m", "triple", "doctor"],
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))

        from . import autostart

        tray = start_tray(is_live=lambda: bool(loop.live), set_live=loop.set_live,
                          open_settings=open_settings_window, run_check=run_check, quit=leave.set,
                          starts_with_windows=autostart.is_on,
                          set_starts_with_windows=lambda on: autostart.set_on(on, live=cfg.live))
    shown_live = bool(loop.live)
    try:
        while not leave.wait(0.5):
            if tray is not None and bool(loop.live) != shown_live:  # Ctrl+Alt+L or "트리플" changed it
                shown_live = bool(loop.live)
                tray.refresh(shown_live)
    except KeyboardInterrupt:
        pass
    finally:
        # Each part is closed on its own: one that fails (a display already gone) must not leave the
        # microphone open or Claude Code running.
        parts = [hotkey.close, recorder.close, live_key.close, type_key.close, session.close, speech.close,
                 overlay.close, guard.close]
        if tray is not None:
            parts.insert(0, tray.stop)
        if loop.listener is not None:
            parts.insert(4, loop.listener.stop)
        if talker is not None:
            parts.insert(5, talker.close)
        for close in parts:
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    return 0


def cmd_app(args) -> int:
    from .app_window import run

    return run(hidden=args.hidden)


def cmd_bridge(args) -> int:
    from .bridge import run

    return run(_cfg_from_args(args))


def cmd_bench(args) -> int:
    import json

    from .readiness import bench, default_bench

    rows = bench(default_bench(_cfg_from_args(args), with_claude=args.claude), repeat=args.repeat)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
        return 0
    for r in rows:
        if r["ok"]:
            print(f"  {r['step']:<45} median {r['median_ms']:>8.1f} ms   max {r['max_ms']:>8.1f} ms")
        else:
            print(f"  {r['step']:<45} FAIL  {r['detail']}")
    return 0 if all(r["ok"] for r in rows) else 1


def cmd_autostart(args) -> int:
    if sys.platform != "win32":
        print("[triple] starting with Windows is for Windows")
        return 1
    from . import autostart

    if args.state in ("on", "off"):
        autostart.set_on(args.state == "on", live=args.live)
    print(f"[triple] starts with Windows: {'on' if autostart.is_on() else 'off'}"
          + (f" ({autostart.command(live=args.live)})" if args.state == "on" else ""))
    return 0


def cmd_report(args) -> int:
    from .config import _open_in_editor
    from .report import write_report

    print("[triple] making the report (the check and a speed test take a minute)...", file=sys.stderr)
    path = write_report(bench=not args.no_bench)
    print(f"[triple] report: {path}")
    if not args.no_open:
        _open_in_editor(path)
    return 0


def cmd_schedule(args) -> int:
    from .schedule import Schedules, cancel_schedule, describe, schedule_task, status

    if args.action == "add":
        if not args.when or not args.task:
            print('usage: triple schedule add "매일 9시" "메일 정리해줘" [--live]')
            return 2
        try:
            print(schedule_task(args.when, " ".join(args.task), live=args.live))
        except (ValueError, RuntimeError) as exc:
            print(f"[triple] {exc}")
            return 1
        return 0
    if args.action == "remove":
        ok = args.when and args.when.isdigit() and cancel_schedule(int(args.when))
        print(f"removed #{args.when}" if ok else f"no schedule #{args.when}")
        return 0 if ok else 1
    items = Schedules().all()
    for x in items:
        print(f"#{x['id']}  {describe(x['when'])}  {status(x)}  {x['task']}")
    if not items:
        print('no schedules: triple schedule add "매일 9시" "메일 정리해줘"')
    return 0


def cmd_phone(args) -> int:
    from . import phone

    if args.state == "off":
        phone.turn_off()
        print("휴대폰 알림을 껐어요.")
        return 0
    if args.state == "test":
        print("보냈어요." if phone.send("Triple 시험 알림이에요.") else "보내지 못했어요 (triple phone 으로 먼저 연결하세요).")
        return 0
    from getpass import getpass

    print("1) 휴대폰 텔레그램에서 @BotFather 에게 /newbot 을 보내 봇을 만들어요.\n"
          "2) 만든 봇과의 대화를 열고 아무 말이나 보내요.\n"
          "3) BotFather가 준 키를 여기에 붙여 넣어요 (화면에 보이지 않아요. 이 PC에만 저장돼요).")
    try:
        print(f"연결됐어요: {phone.set_up(getpass('키: '))}. 끄려면 triple phone off")
    except (ValueError, RuntimeError) as exc:
        print(f"연결하지 못했어요: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_scheduled(args) -> int:
    from .schedule import run_scheduled

    return 0 if run_scheduled(args.id, asked=args.now, again=args.again) is not None else 1


def open_settings_window() -> None:
    """The settings window in its own process (the voice process has the overlay's Tk already)."""
    import subprocess

    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    isolated = ["-I"] if sys.flags.isolated else []  # as this process: never the current folder's code
    subprocess.Popen([str(w if w.exists() else exe), *isolated, "-m", "triple", "config"],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def cmd_config(args) -> int:
    from .config import open_config

    if args.path:
        print(default_config_path())
        return 0
    if getattr(args, "detach", False):
        open_settings_window()
        return 0
    if getattr(args, "file", False):
        path = open_config()
        print(f"[triple] settings: {path} (restart Triple after saving)")
        return 0
    try:
        from .settings_window import open_window
    except ImportError:  # Python without tkinter: the file
        path = open_config()
        print(f"[triple] settings: {path} (restart Triple after saving)")
        return 0
    return open_window()


def cmd_doctor(args) -> int:
    if getattr(args, "monitors", False):
        from .monitors import check_monitors
        from .screen import enable_dpi_awareness

        enable_dpi_awareness()
        good, lines = check_monitors()
        print("\n".join(lines))
        return 0 if good else 1
    if getattr(args, "json", False):
        import json

        from . import readiness as rd

        cfg = load_config(Path(args.config) if getattr(args, "config", None) else None)
        print(json.dumps(rd.readiness(rd.default_checks(cfg)), ensure_ascii=False))
        return 0
    ok = True

    def check(label, fn):
        nonlocal ok
        try:
            detail = fn()
            print(f"  ok   {label}{': ' + detail if detail else ''}")
        except Exception as exc:  # noqa: BLE001
            ok = False
            print(f"  FAIL {label}: {exc}")

    print(f"triple {__version__}")
    check("config", lambda: str(default_config_path()) if default_config_path().exists() else "defaults (no file)")

    def update():
        from .updates import update_notice

        return update_notice(load_config(None)) or f"{__version__} is the latest"
    check("version", update)

    def screen():
        from .screen import Screen

        s = Screen()
        w, h = s.geometry.shot_size
        return f"{s.geometry.width}x{s.geometry.height} -> screenshots {w}x{h}"

    check("screen capture", screen)

    def monitors():
        from .screen import list_monitors

        mons = list_monitors()
        return "; ".join(
            f"{i}: {m['width']}x{m['height']} at ({m['left']},{m['top']})" for i, m in enumerate(mons, 1)
        )

    check("displays (--monitor N)", monitors)
    check("input (pynput)", lambda: __import__("pynput") and "")
    check("overlay (tkinter)", lambda: __import__("tkinter") and "")

    def creds():
        import os
        import shutil
        import subprocess

        if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
            return "from environment"
        ant = shutil.which("ant")
        if ant:
            out = subprocess.run([ant, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=20).stdout
            if "(active) *" in out:
                return "signed in with `ant auth login`"
        return None

    def claude_code():
        from .claude_session import find_claude

        path = find_claude()
        if not path:
            raise RuntimeError("not found: install Claude Code, run `claude` once and sign in with your Claude plan")
        return path

    def neural_voice():
        from .speech import missing_for_edge

        if missing := missing_for_edge():
            raise RuntimeError(f"needs {', '.join(missing)}: pip install \"triple[edge]\"; until then the Windows voice speaks")
        return None

    try:
        chosen = load_config(Path(args.config) if getattr(args, "config", None) else None).voice_engine
    except Exception:  # noqa: BLE001 - what is wrong with the settings is said above
        chosen = "windows"
    if chosen == "edge":
        check("neural voice", neural_voice)

    def tools():
        import tempfile

        from .app import console_python
        from .claude_session import try_tools, write_mcp_config

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
            extra = ["--config", str(Path(args.config).resolve())] if getattr(args, "config", None) else []
            began = time.monotonic()
            many = try_tools(write_mcp_config(Path(work) / "mcp.json", live=False, speak=False, python=console_python(), extra_args=extra))
        return f"{many} tools in {time.monotonic() - began:.1f} s"

    def this_pc():
        from .pc import cores, is_slow, memory_gb

        try:
            slow = is_slow(load_config(getattr(args, "config", None)))
        except Exception:  # noqa: BLE001 - a mistake in the settings has its own line
            slow = is_slow()
        return f"{cores()} processors, {memory_gb():.0f} GB" + (": taken for a slow one, Triple waits longer and keeps less ready" if slow else "")

    check("This PC", this_pc)
    check("Claude's hands and eyes (the MCP server)", tools)
    # Voice, the Claude app and the MCP server run on your Claude plan through Claude Code.
    check("Claude Code (voice, Claude app)", claude_code)
    # Only `triple run` and `triple daemon` use the Claude API: a missing key is a note, not a failure.
    try:
        how = creds()
    except Exception:  # noqa: BLE001 - `ant` misbehaving is no reason to fail the doctor
        how = None
    if how:
        print(f"  ok   Claude API key: {how}")
    else:
        print("  --   Claude API key: not set (only `triple run` and `triple daemon` need one: `ant auth login`)")
    return 0 if ok else 1


def cmd_may_look(args) -> int:
    from .briefing import hook

    print(hook(sys.stdin.buffer.read().decode("utf-8", "replace")))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="triple", description="Claude computer use for Windows.")
    parser.add_argument("--version", action="version", version=f"triple {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--config", help="path to config.toml")
        p.add_argument("--model")
        p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
        p.add_argument("--max-steps", type=int)
        p.add_argument("--monitor", type=int, help="display to use: 1 = primary (see `triple doctor`)")
        p.add_argument("--live", action="store_true", help="actually click and type (default: dry run)")
        p.add_argument("--teach", action="store_true", help="only point at things on screen; never act")
        p.add_argument("--no-overlay", action="store_true")
        p.add_argument("--fastest", action="store_true",
                       help="fastest preset: Haiku with low effort, instant mouse, quick typing and speech")
        p.add_argument("--speak", action="store_true", help="let the speak tool read updates aloud")

    p_run = sub.add_parser("run", help="run one task")
    p_run.add_argument("task")
    common(p_run)
    p_run.set_defaults(fn=cmd_run)

    p_daemon = sub.add_parser("daemon", help="wait for the hotkey and take tasks")
    common(p_daemon)
    p_daemon.set_defaults(fn=cmd_daemon)

    p_mcp = sub.add_parser("mcp", help="serve Triple as an MCP server over stdio")
    common(p_mcp)
    p_mcp.add_argument("--own-mode", action="store_true", help=argparse.SUPPRESS)  # --live or not decides, always
    p_mcp.add_argument("--voice", action="store_true",
                       help="voice inside the Claude app: the listen tool, and speak turned on")
    p_mcp.add_argument("--no-task-tools", action="store_true",
                       help="leave out triple_run_task and friends (Triple's own Claude API agent)")
    p_mcp.add_argument("--app", action="store_true", help="started by Triple's own window (triple app)")
    p_mcp.add_argument("--helper", type=int, default=0, help="one of the window's helpers: file tools only, its own stop")
    p_mcp.set_defaults(fn=cmd_mcp)

    p_app = sub.add_parser("app", help="Triple's own window: chat with Claude and let it work on this PC (your plan)")
    p_app.add_argument("--hidden", action="store_true", help="start in the notification area")
    p_app.set_defaults(fn=cmd_app)

    p_voice = sub.add_parser("voice", help="hold the hotkey and talk; Claude acts on your Claude plan")
    common(p_voice)
    p_voice.add_argument("--single", action="store_true",
                         help="one Claude that talks and acts in turn, instead of a talker and a worker at once")
    p_voice.add_argument("--always", action="store_true",
                         help="always listening, answers when called '트리플' (the default)")
    p_voice.add_argument("--push-to-talk", action="store_true",
                         help="start without always-listening: hold the hotkey to talk (Ctrl+Alt+L turns it on)")
    p_voice.set_defaults(fn=cmd_voice)

    p_bridge = sub.add_parser("bridge", help="ears and voice for the Triple pane in the Claude app (JSON lines)")
    common(p_bridge)
    p_bridge.set_defaults(fn=cmd_bridge)

    p_bench = sub.add_parser("bench", help="time screenshots, voice detection, Whisper (and Claude) on this PC")
    common(p_bench)
    p_bench.add_argument("--claude", action="store_true", help="also time one short answer from Claude (your plan)")
    p_bench.add_argument("--repeat", type=int, default=5)
    p_bench.add_argument("--json", action="store_true")
    p_bench.set_defaults(fn=cmd_bench)

    p_auto = sub.add_parser("autostart", help="start `triple voice` when you sign in to Windows (tray icon)")
    p_auto.add_argument("state", nargs="?", choices=["on", "off", "status"], default="status")
    p_auto.add_argument("--live", action="store_true", help="start acting (default: preview)")
    p_auto.set_defaults(fn=cmd_autostart)

    p_sch = sub.add_parser("schedule", help='run a task by itself at a time: add "매일 9시" "메일 정리해줘", list, remove N')
    p_sch.add_argument("action", nargs="?", choices=["add", "list", "remove"], default="list")
    p_sch.add_argument("when", nargs="?", help='when (add): "매일 9시", "평일 오전 8시 30분", "내일 15:00"; the number (remove)')
    p_sch.add_argument("task", nargs="*", help="what to do (add)")
    p_sch.add_argument("--live", action="store_true", help="really act (default: preview)")
    p_sch.set_defaults(fn=cmd_schedule)

    p_ph = sub.add_parser("phone", help="results of scheduled tasks on your phone (your own Telegram bot): on, off, test")
    p_ph.add_argument("state", nargs="?", default="on", choices=["on", "off", "test"])
    p_ph.set_defaults(fn=cmd_phone)

    p_look = sub.add_parser("may-look")  # Claude Code asks it before each tool of the morning's look (triple.briefing)
    p_look.set_defaults(fn=cmd_may_look)

    p_run = sub.add_parser("scheduled", help="run schedule N now (Windows Task Scheduler calls this)")
    p_run.add_argument("id", type=int)
    p_run.add_argument("--now", action="store_true", help="also when its time is long over")
    p_run.add_argument("--again", action="store_true", help=argparse.SUPPRESS)
    p_run.set_defaults(fn=cmd_scheduled)

    p_rep = sub.add_parser("report", help="one file with the check, speeds, settings and log, to share when asking for help")
    p_rep.add_argument("--no-open", action="store_true", help="do not open it in Notepad")
    p_rep.add_argument("--no-bench", action="store_true", help="leave out the speed test (it loads the speech model)")
    p_rep.set_defaults(fn=cmd_report)

    p_cfg = sub.add_parser("config", help="open the settings window (memory, schedules, learned tasks, history too)")
    p_cfg.add_argument("--path", action="store_true", help="only print where the settings file is")
    p_cfg.add_argument("--file", action="store_true", help="open the settings file itself (every setting explained)")
    p_cfg.add_argument("--detach", action="store_true", help="open the window in its own process and return at once")
    p_cfg.set_defaults(fn=cmd_config)

    p_doc = sub.add_parser("doctor", help="check this machine")
    p_doc.add_argument("--json", action="store_true", help="machine-readable readiness for the Triple pane")
    p_doc.add_argument("--monitors", action="store_true", help="point at five places on every monitor and compare")
    p_doc.add_argument("--config", help="path to config.toml")
    p_doc.set_defaults(fn=cmd_doctor)

    args = parser.parse_args(argv)
    name = getattr(args.fn, "__name__", "")
    from .where import remember_python

    remember_python()  # so /triple in the Claude app finds this install by itself
    windowless = sys.stderr is None  # pythonw (Start menu, tray): nobody would see an error
    if name in ("cmd_voice", "cmd_mcp", "cmd_bridge", "cmd_daemon", "cmd_run", "cmd_scheduled", "cmd_config",
                "cmd_app"):
        from .logs import start_log

        start_log(name[4:])  # what it says on the console also goes to the log file
    try:
        return args.fn(args)
    except Exception as exc:  # noqa: BLE001 - shown, then raised for the log
        if windowless and name != "cmd_scheduled":  # a scheduled run has nobody there to click it away
            _error_box(f"{type(exc).__name__}: {exc}")
        raise


def _error_box(text: str) -> None:
    from .logs import log_path

    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, f"Triple을 켜지 못했어요.\n\n{text}\n\n자세한 기록: {log_path()}",
                                         "Triple", 0x10 | 0x10000)  # error icon, in front
    except (AttributeError, OSError):
        pass


if __name__ == "__main__":
    sys.exit(main())
