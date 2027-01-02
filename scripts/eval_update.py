"""Is a newer Triple really put in from the window of an earlier one? Installed 2.9.9 (this code) -> 2.10.0, on a real Windows."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

OLD = sys.argv[1] if len(sys.argv) > 1 else "2.9.9"
NEW = sys.argv[2] if len(sys.argv) > 2 else "2.10.1"
PY = r"C:\Program Files\Triple\python\python.exe"
bad = 0


def row(name, ok, more=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, more, flush=True)


def ask(code, **kw):
    r = subprocess.run([PY, "-I", "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=600, **kw)
    return (r.stdout + r.stderr[-1500:]).strip()


def version():
    return ask("import triple; print(triple.__version__)") if Path(PY).exists() else "none"


def listed():
    """Asked of the registry: a Python out of the folder that is being exchanged would be in the way."""
    import winreg
    out = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as key:
        for n in range(winreg.QueryInfoKey(key)[0]):
            with winreg.OpenKey(key, winreg.EnumKey(key, n)) as one:
                try:
                    if winreg.QueryValueEx(one, "DisplayName")[0] == "Triple":
                        out.append(winreg.QueryValueEx(one, "DisplayVersion")[0])
                except OSError:
                    pass
    return out


def apps():
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | ForEach-Object CommandLine"], capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if "triple app" in line]


def until(what, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if got := what():
            return got
        time.sleep(1)
    return what()


old, new = (next(Path(d).glob("*.msi")).resolve() for d in ("earlier", "msi"))
sha = hashlib.sha256(new.read_bytes()).hexdigest()
r = subprocess.run(["msiexec", "/i", str(old), "/qn"])
row(f"{OLD} installed", version() == OLD, (r.returncode, version()))
row("it knows that its installer put it in", ask("from triple.updates import by_msi; print(by_msi())") == "True")
row("another Python does not", subprocess.run([sys.executable, "-c", "from triple.updates import by_msi; print(by_msi())"], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": "."}).stdout.strip() == "False")

# the real GitHub: the newest release there, downloaded and compared
t = time.time()
got = ask("from triple.updates import fetch_msi\nsaid=[]\np, s, v = fetch_msi(current='2.0.0', told=said.append)\nprint(p.stat().st_size, v, said[-1], s[:8])")
row("the newest release is fetched and compared", " 100 " in got, (got, f"{time.time() - t:.0f} s"))
got = ask("import triple.updates as u, json\nreal=u._fetch\n"
          "def other(url):\n d=json.loads(real(url))\n for a in d['assets']: a['digest']='sha256:'+'0'*64\n return json.dumps(d)\n"
          "try:\n u.fetch_msi(current='2.0.0', fetch=other)\nexcept ValueError as e: print('REFUSED', e, list(u.folder().glob('*')))")
row("one that differs is thrown away", got.startswith("REFUSED") and got.endswith("[]"), got)

config = Path(os.environ["APPDATA"], "triple", "skills.json")
config.parent.mkdir(parents=True, exist_ok=True)
config.write_text(json.dumps([{"name": "내 일", "at": "", "steps": [{"action": "key", "keys": "ctrl+s"}]}]), encoding="utf-8")
before = config.read_bytes()


def go(msi, sum_):
    """As the button does it: from a running pythonw, which then ends."""
    subprocess.Popen([PY.replace("python.exe", "pythonw.exe"), "-I", "-c",
                      f"from pathlib import Path; from triple.updates import install, folder; import shutil, time; folder().mkdir(parents=True, exist_ok=True); p=folder()/'Triple-2.10.0-x64.msi'; shutil.copy(r'{msi}', p); install(p, '{sum_}', '2.10.0'); time.sleep(2)"])


(Path(os.environ["LOCALAPPDATA"], "triple", "update") / "code.txt").unlink(missing_ok=True)
go(new, "0" * 64)  # changed after it was compared
row("a file changed afterwards is not installed; Triple opens again", bool(until(apps, 90)) and version() == OLD, (version(), apps()))
time.sleep(3)
subprocess.run(["taskkill", "/f", "/im", "pythonw.exe"], capture_output=True)
(Path(os.environ["LOCALAPPDATA"], "triple", "update") / "code.txt").unlink(missing_ok=True)
t = time.time()
go(new, sha)
until(lambda: Path(os.environ["LOCALAPPDATA"], "triple", "update", "code.txt").exists(), 400)
place = Path(os.environ["LOCALAPPDATA"], "triple", "update")
print("code", (place / "code.txt").read_text() if (place / "code.txt").exists() else "none", [p.name for p in place.iterdir()], listed(), flush=True)
log = place / "install.log"
if log.exists():
    text = log.read_bytes(); text = text.decode("utf-16" if text[:2] == b"\xff\xfe" else "mbcs", "replace")
    print("\n".join([line for line in text.splitlines() if line.strip()][-45:]), flush=True)
row(f"{NEW} is there", version() == NEW, (version(), f"{time.time() - t:.0f} s"))
row("its window is open again", bool(until(apps, 60)), (apps(), f"{time.time() - t:.0f} s"))
row("the downloaded file is gone", bool(until(lambda: not list(Path(os.environ["LOCALAPPDATA"], "triple", "update").glob("*.msi")), 30)))
row("what the user had is there", config.read_bytes() == before)
row("only one is listed", listed() == [NEW], listed())
sys.exit(bool(bad))
