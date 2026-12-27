"""What is loaded beside the wait for a command must not wait for that command (Windows)."""
import subprocess
import sys
import threading
from importlib.util import find_spec
from pathlib import Path

import pytest

CHILD = """
import subprocess, sys, threading
from triple.pipes import stdin_for_commands

stdin_for_commands()

def load():
    __import__(sys.argv[1])
    print("loaded", flush=True)

threading.Thread(target=load, daemon=True).start()
for line in sys.stdin:
    if line.strip() == "quit":
        break
    child = subprocess.run([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], stdout=subprocess.PIPE, text=True)
    print("heard " + line.strip() + " " + child.stdout.strip(), flush=True)
print("over", flush=True)
"""


@pytest.mark.parametrize("what", ["numpy", "ctranslate2", "onnxruntime", "openpyxl", "json"])
def test_a_library_loads_while_the_next_command_is_waited_for(what):
    if find_spec(what) is None:
        pytest.skip(f"no {what} here")
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-c", CHILD, what], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, encoding="utf-8", cwd=Path(__file__).resolve().parents[1])
    said: list[str] = []
    got = {"loaded": threading.Event(), "heard": threading.Event(), "over": threading.Event()}

    def read():
        for line in p.stdout:
            said.append(line.strip())
            got[line.split()[0]].set()

    threading.Thread(target=read, daemon=True).start()
    try:
        assert got["loaded"].wait(40), "it stands still until something is said"
        if sys.platform == "win32":  # elsewhere a child would take what is meant for its parent: nothing was moved
            p.stdin.write("말 걸기\n")
            p.stdin.flush()
            assert got["heard"].wait(20) and "heard 말 걸기 0" in said, "the commands go on, and no child gets them"
        p.stdin.write("quit\n")
        p.stdin.flush()
        assert got["over"].wait(20)
    finally:
        p.kill()
