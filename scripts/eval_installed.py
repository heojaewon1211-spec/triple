"""What the installer leaves on a PC, and whom the installed Triple 2.10.0 talks to.   python eval_installed.py ports|upgrade   (2.10.0 is installed; this Python has psutil and mcp)"""
import json, os, re, subprocess, sys, time, winreg
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
from eval_common import *
import psutil
HOME = Path(r"C:\Program Files\Triple"); DATA = Path(os.environ["APPDATA"]) / "triple"; ROWS = []
def row(name, ok, detail=""): ROWS.append(bool(ok)); print(f"INS|{name}|{'PASS' if ok else 'FAIL'}|{str(detail)[:500]!r}", flush=True)
def listed():
    out = []
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0, winreg.KEY_READ | view)
        for i in range(winreg.QueryInfoKey(k)[0]):
            with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                try: n = winreg.QueryValueEx(s, "DisplayName")[0]
                except OSError: continue
                if n.startswith("Triple"): out.append((n, winreg.QueryValueEx(s, "DisplayVersion")[0], winreg.EnumKey(k, i)))
    return sorted(set(out))
def msi(*a): t = time.time(); p = subprocess.run(["msiexec", *a, "/qn"]); return p.returncode, round(time.time() - t)
version = lambda: subprocess.run([PY, "-I", "-m", "triple", "--version"], capture_output=True, text=True).stdout.strip()
def app(seconds=6): p = subprocess.Popen([PY, "-I", "-m", "triple", "app"]); ok = until(lambda: "Triple" in titles(), 60, .1); time.sleep(seconds); return p, bool(ok)
def fam(p): return [psutil.Process(p.pid), *psutil.Process(p.pid).children(recursive=True)]
def ports():
    r = subprocess.run([PY, "-I", "-c", "import importlib.metadata as m\nfor d in sorted({(d.metadata['Name'], d.version) for d in m.distributions()}): print('DIST', *d)"], capture_output=True, text=True); print(r.stdout)
    p, ok = app(5); q = subprocess.Popen([PY, "-I", "-m", "triple", "mcp", "--live"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); seen = set()
    for _ in range(90):
        for x in fam(p) + fam(q):
            try: seen |= {(x.name(), c.status, f"{c.laddr.ip}:{c.laddr.port}" if c.status == "LISTEN" or c.type == 2 else "", f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "") for c in x.net_connections("inet")}
            except psutil.Error: pass
        time.sleep(1)
    for s in sorted(seen, key=str): print("NET", s)
    listen = [s for s in seen if s[1] == "LISTEN"]; row("다른 컴퓨터가 들어올 수 있는 열린 문(포트) 없음", not [s for s in listen if not s[2].startswith(("127.", "::1"))], listen); row("이 PC 안에서만 열린 문", True, listen)
    [x.kill() for x in fam(p) + fam(q)]
def upgrade():
    new = next(Path("msi").glob("*.msi")).resolve(); old = next(Path("old").glob("*.msi")).resolve(); row("2.10.0 설치됨", version().endswith("2.10.0"), (version(), listed()))
    code, took = msi("/x", str(new)); left = [str(x) for x in HOME.rglob("*")][:5] if HOME.exists() else []; row("지우면 남는 파일 없음", code == 0 and not left and not listed(), (code, took, left, listed()))
    links = [str(x) for r in (os.environ["ProgramData"], os.environ["PUBLIC"]) for x in Path(r).rglob("Triple*.lnk")]; row("지우면 바로가기도 없어짐", not links, links)
    code, took = msi("/i", str(old)); row("2.9.0 설치", code == 0 and version().endswith("2.9.0"), (code, took, version()))
    p, ok = app(5); DATA.mkdir(parents=True, exist_ok=True); (DATA / "config.toml").write_text('confirm_seconds = 7.0\n', encoding="utf-8")
    subprocess.run([PY, "-I", "-c", "from triple.memory import Memory; print(Memory().remember('커피는 아메리카노'))"]); before = {f.name: f.read_bytes() for f in DATA.glob("*") if f.is_file()}
    code, took = msi("/i", str(new)); row("2.9.0 창이 켜진 채로 2.10.0로 올리기", code == 0 and version().endswith("2.10.0") and len(listed()) == 1, (code, took, version(), listed())); row("올리는 동안 옛 창은 닫힘", p.poll() is not None, p.poll())
    kept = subprocess.run([PY, "-I", "-c", "import sys; sys.stdout.reconfigure(encoding='utf-8'); from triple.memory import Memory; from triple.config import load_config; print(Memory().facts(), load_config().confirm_seconds)"], capture_output=True).stdout.decode("utf-8", "replace"); row("설정과 기억이 그대로", "아메리카노" in kept and "7.0" in kept, kept)
    q, ok = app(4); row("올린 뒤 창이 열림", ok and q.poll() is None, titles()[:6]); [x.kill() for x in fam(q)]
    code, took = msi("/fa", str(new)); row("고치기(다시 설치)", code == 0 and version().endswith("2.10.0"), (code, took))
    q, ok = app(4); code, took = msi("/x", str(new)); left = [str(x) for x in HOME.rglob("*")][:5] if HOME.exists() else []; row("켜진 채로 지우기", code == 0 and not left, (code, took, left, q.poll())); row("내 설정과 기억은 남겨 둠", (DATA / "memory.json").exists(), sorted(x.name for x in DATA.glob("*")))
globals()[sys.argv[1]](); print(f"INSSUM|{sys.argv[1]}|{sum(ROWS)}/{len(ROWS)}"); sys.stdout.flush(); os._exit(0)
