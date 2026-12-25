"""Triple for someone whose Windows user name is Korean: every folder it uses has Korean letters and a space.

Each part runs in a Python of its own, so one that ends hard does not take the others along. The ears need a voice
(Microsoft's, online). Exit code 1 when a part fails.

    python scripts/korean_check.py [--only ears]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAID = "크롬 들어가서 이메일 확인해줘"

POWERSHELL = """
from triple.schedule import run_powershell
r = run_powershell("Write-Output '한글 시험 뷁'")
assert r.stdout.strip() == "한글 시험 뷁", r.stdout
r = run_powershell("Write-Error '없는 폴더예요'; exit 3")
assert r.returncode == 3 and "없는 폴더예요" in r.stderr.replace("\\n", "").replace("\\r", ""), r.stderr
print("both ways")
"""
SCHEDULE = """
from triple.schedule import Schedules, cancel_schedule, run_powershell, schedule_task
said = schedule_task("매일 오후 3시", "민수에게 '안녕' 메일 보내기")
item = Schedules().all()[0]
r = run_powershell(f"(Get-ScheduledTask -TaskPath '\\\\Triple\\\\' -TaskName 'Triple {item['id']}').State")
assert r.stdout.strip() in ("Ready", "3"), (r.stdout, r.stderr)
assert cancel_schedule(item["id"])
print(said)
"""
FILES = """
from pathlib import Path
from triple import documents, sheets
from docx import Document
f = Path.home() / "Documents" / "보고서 최종.docx"
f.parent.mkdir(exist_ok=True)
d = Document(); d.add_paragraph("12월 24일 회의"); d.save(f)
print(documents.write(documents.plan(str(f), [{"replace": "24일", "with": "25일"}])))
assert "12월 25일 회의" in documents.read(str(f))
t = Path.home() / "Documents" / "명단.csv"
t.write_bytes("이름,나이\\r\\n홍길동,30\\r\\n".encode("cp949"))
assert "홍길동" in sheets.read(str(t))
print(sheets.write(sheets.plan(str(t), "A3", [["김영희", 28]])))
assert "김영희" in t.read_bytes().decode("cp949")
"""
CLAUDE = """
import os, sys
from pathlib import Path
from triple.app import find_claude, signed_in
from triple.claude_session import ClaudeSession, TextDelta, TurnEnd
npm = Path(os.environ["APPDATA"]) / "npm"
npm.mkdir(parents=True)
(npm / "pretend.py").write_text('''
import json, sys
if "status" in sys.argv:
    print(json.dumps({"loggedIn": True})); sys.exit()
for line in sys.stdin.buffer:
    said = json.loads(line.decode("utf-8"))["message"]["content"]
    for m in ({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": said}}},
              {"type": "result", "subtype": "success", "result": said}):
        sys.stdout.buffer.write((json.dumps(m, ensure_ascii=False) + chr(10)).encode("utf-8"))
    sys.stdout.buffer.flush()
''', encoding="utf-8")
(npm / "claude.cmd").write_text(f'@"{sys.executable}" "%~dp0pretend.py" %*\\r\\n', encoding="ascii")
os.environ["PATH"] = os.environ["SystemRoot"] + "\\\\System32"
claude = find_claude()
assert claude and claude.endswith("claude.cmd"), claude
assert signed_in(claude) is True
s = ClaudeSession(lambda resume: [claude, "-p"], cwd=str(Path.home()))
got = list(s.send("메모장에 '뷁 😀' 적어줘"))
s.close()
assert got == [TextDelta("메모장에 '뷁 😀' 적어줘"), TurnEnd(True, "메모장에 '뷁 😀' 적어줘")], got
print("goes there and back as it was")
"""
DOCTOR = """
import subprocess, sys
r = subprocess.run([sys.executable, "-m", "triple", "doctor"], capture_output=True, timeout=120)
out = (r.stdout + r.stderr).decode("utf-8")
assert "Traceback" not in out and "UnicodeEncodeError" not in out, out
print(len(out.splitlines()), "lines")
"""
WHISPER = """
import sys
from pathlib import Path
from triple.config import Config
from triple.hearing import make_transcriber
ears = make_transcriber(Config())
ears.load()
got = ears.transcribe(Path(sys.argv[1]).read_bytes())
print(got)
assert "이메일" in got
"""
FAST = """
import sys
from pathlib import Path
import numpy
from triple.config import default_config_path
from triple.fastears import make_recognizer
r = make_recognizer(["크롬", "이메일"], default_config_path().parent)
s = r.create_stream()
s.accept_waveform(16000, numpy.frombuffer(Path(sys.argv[1]).read_bytes(), numpy.int16).astype(numpy.float32) / 32768)
s.accept_waveform(16000, numpy.zeros(12000, numpy.float32))
while r.is_ready(s):
    r.decode_stream(s)
got = str(r.get_result(s))
print(got)
assert "이메일" in got
"""
FAST_COPY = """
from triple import fastears
fastears.openable.__defaults__ = (str, None)  # a disk without the old short names
""" + FAST
APP = """
import subprocess, sys
r = subprocess.run([sys.executable, sys.argv[2] + "/scripts/app_check.py"], capture_output=True, timeout=300)
out = r.stdout.decode("utf-8", "replace")
bad = [line for line in out.splitlines() if line.startswith("ROW") and ", false," in line]
print(out.count("ROW "), "checks of the window")
assert r.returncode == 0 and "ROW " in out and not bad, (r.returncode, bad, r.stderr.decode("utf-8", "replace")[-800:])
"""
# Last: it locks this PC's screen for good (the runner's; not run unless it is asked for by its name).
LOCK = """
import ctypes, time
from triple.apps import screen_locked
before = screen_locked()
ctypes.windll.user32.LockWorkStation()
time.sleep(4)
print("before:", before, " after locking:", screen_locked())
assert not before and screen_locked()
"""
PARTS = {"powershell": POWERSHELL, "schedule": SCHEDULE, "files": FILES, "claude": CLAUDE, "doctor": DOCTOR,
         "ears: Whisper": WHISPER, "ears: the quick one": FAST,
         "ears: the quick one, no short names": FAST_COPY, "window": APP, "lock": LOCK}


def voice(to: Path) -> None:
    import numpy as np

    from triple.speech import _edge_synth, decode_mp3

    pcm, rate = decode_mp3(_edge_synth(SAID, "ko-KR-SunHiNeural", "+0%"))
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    to.write_bytes(np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x).astype(np.int16).tobytes())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="parts whose name has this in it")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    parts = {k: v for k, v in PARTS.items() if args.only in k and (k != "lock" or args.only == "lock")}
    failed = 0
    for name, code in parts.items():
        home = Path(tempfile.mkdtemp()) / "홍길동 PC"
        env = {**os.environ, "PYTHONPATH": str(ROOT), "USERPROFILE": str(home), "HOME": str(home)}
        env.pop("HF_HOME", None)
        for var, folder in (("APPDATA", "AppData/Roaming"), ("LOCALAPPDATA", "AppData/Local"), ("TEMP", "AppData/Local/Temp"),
                            ("TMP", "AppData/Local/Temp")):
            (home / folder).mkdir(parents=True, exist_ok=True)
            env[var] = str(home / folder)
        for folder in ("Desktop", "Documents", "Downloads"):  # as every user has them
            (home / folder).mkdir(exist_ok=True)
        sound = home / "소리.pcm"
        try:
            if name.startswith("ears"):
                voice(sound)
            # -X utf8=0: as on the user's PC, where nobody set anything; only what is printed here is UTF-8
            r = subprocess.run([sys.executable, "-X", "utf8=0", "-c", "import sys; sys.stdout.reconfigure(encoding='utf-8')\n" + code,
                                str(sound), str(ROOT)], env=env, cwd=home, capture_output=True, timeout=400)
            out = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").strip()
            ok = r.returncode == 0
        except Exception as exc:  # noqa: BLE001 - the other parts still say how they do
            ok, out = False, f"{type(exc).__name__}: {exc}"
        failed += not ok
        print(("PASS  " if ok else "FAIL  ") + name + "  - " + (out.splitlines()[0][:200] if ok and out else out[-1500:]), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
