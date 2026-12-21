"""The overlay's Tk objects must be freed in the Tk thread: freeing them elsewhere aborts the process."""
import subprocess
import sys
import textwrap

import pytest

SCRIPT = textwrap.dedent("""
    import gc, sys, threading, time
    sys.path.insert(0, %r)
    from triple.overlay import Overlay
    o = Overlay(0, 0, 800, 600); o.start(); o.status("hello")
    t = threading.Thread(target=lambda: o.confirm("x", 0.3), daemon=True); t.start(); t.join(3)
    o.close()
    time.sleep(0.3)
    gc.collect()
    print("clean exit")
""")


def test_closing_after_a_confirmation_does_not_abort():
    try:
        import tkinter  # noqa: F401
    except ImportError:
        pytest.skip("no tkinter in this Python")
    root = __file__.rsplit("/tests/", 1)[0]
    r = subprocess.run([sys.executable, "-c", SCRIPT % root], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "clean exit" in r.stdout, r.stderr[-300:]


ASK = textwrap.dedent("""
    import sys, threading, time
    sys.path.insert(0, %r)
    from triple.overlay import Overlay
    o = Overlay(0, 0, 800, 600); o.start()
    first = threading.Thread(target=o.ask_task, daemon=True); first.start()
    time.sleep(0.3)
    start = time.monotonic(); second = o.ask_task()
    print("second", second, round(time.monotonic() - start, 2), flush=True)  # os._exit skips the flush
    o.close(); import os; os._exit(0)
""")


def test_a_second_typing_box_is_not_opened():
    try:
        import tkinter  # noqa: F401
    except ImportError:
        pytest.skip("no tkinter in this Python")
    root = __file__.rsplit("/tests/", 1)[0]
    r = subprocess.run([sys.executable, "-c", ASK % root], capture_output=True, text=True, timeout=30)
    line = [l for l in r.stdout.splitlines() if l.startswith("second")][0]
    assert line.split()[1] == "None" and float(line.split()[2]) < 1.0
