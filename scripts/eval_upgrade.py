"""How long an update takes, and whether what is there afterwards is what a fresh installation puts there.   python eval_upgrade.py <folder with the msi files>
2.8.1 -> 2.9.0 as releases did it, 2.9.0 -> 2.10.0, 2.10.0 -> 2.10.1 (the same code, built anew), and a fresh one of each to compare with."""
import hashlib, subprocess, sys, time, winreg
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
HOME, PY = Path(r"C:\Program Files\Triple"), r"C:\Program Files\Triple\python\python.exe"
msis = {v: next(Path(sys.argv[1]).rglob(f"Triple-{v}-x64.msi")).resolve() for v in ("2.8.1", "2.9.0", "2.10.0", "2.10.1")}
bad = 0
def row(name, ok, more=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", name, "|", more, flush=True)
def run(how, v, what):
    t = time.time(); r = subprocess.run(["msiexec", how, str(msis[v]), "/qn", "/norestart", "/l*v", f"{v}-{what.replace(' ', '_')}.log"]).returncode
    print(f"TIME|{what}|{v}|{time.time() - t:.0f} s|code {r}", flush=True); return r
def tree():
    return {str(p.relative_to(HOME)): hashlib.sha1(p.read_bytes()).hexdigest() for p in HOME.rglob("*") if p.is_file()} if HOME.exists() else {}
def version():
    r = subprocess.run([PY, "-I", "-B", "-c", "import triple, triple.app, triple.mcp_server, triple.agent, anthropic, importlib.metadata as m; anthropic.Anthropic(api_key='x'); print(triple.__version__, m.version('triple'))"], capture_output=True, text=True)
    return (r.stdout + r.stderr[-400:]).strip()
def listed():
    out = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as key:
        for n in range(winreg.QueryInfoKey(key)[0]):
            with winreg.OpenKey(key, winreg.EnumKey(key, n)) as one:
                try:
                    if winreg.QueryValueEx(one, "DisplayName")[0] == "Triple": out.append(winreg.QueryValueEx(one, "DisplayVersion")[0])
                except OSError: pass
    return out
def system(name):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as k:
        try: return winreg.QueryValueEx(k, name)[0]
        except OSError: return None
def whole(what, v, fresh=None):
    now = tree(); said = version(); row(f"{what}: {v} runs", said == f"{v} {v}", said); row(f"{what}: one Triple in the list of programs", listed() == [v], listed())
    links = [p for p in (Path(r"C:\Users\Public\Desktop\Triple.lnk"), Path(r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Triple\Triple.lnk")) if p.exists()]
    row(f"{what}: shortcuts, PATH and TRIPLE_PYTHON are there", len(links) == 2 and (system("PATH") or "").count(r"Triple\bin") == 1 and system("TRIPLE_PYTHON") == PY, (len(links), (system("PATH") or "").count(r"Triple\bin"), system("TRIPLE_PYTHON")))
    print(f"FILES|{what}|{v}|{len(now)}", flush=True)
    if fresh is not None:
        less, more, other = fresh.keys() - now.keys(), now.keys() - fresh.keys(), [k for k in now.keys() & fresh.keys() if now[k] != fresh[k]]
        row(f"{what}: every file is the one a fresh installation has", not less and not more and not other, f"missing {len(less)} {sorted(less)[:4]}, left over {len(more)} {sorted(more)[:4]}, different {len(other)} {sorted(other)[:6]}")
    return now
fresh = {}
for v in ("2.10.0", "2.10.1"):
    run("/i", v, "fresh"); fresh[v] = whole("fresh", v); run("/x", v, "remove"); row(f"remove {v}: nothing stays", not tree() and not listed() and system("TRIPLE_PYTHON") is None and r"Triple\bin" not in (system("PATH") or ""), list(tree())[:5])
run("/i", "2.8.1", "fresh"); print("FILES|fresh|2.8.1|", len(tree()))
run("/i", "2.9.0", "update as before"); whole("update as before", "2.9.0")
run("/i", "2.10.0", "update"); whole("update", "2.10.0", fresh["2.10.0"])
run("/i", "2.10.1", "update"); whole("update", "2.10.1", fresh["2.10.1"])
r = run("/i", "2.10.0", "older over newer"); row("an older one is refused and nothing is lost", r != 0 and version() == "2.10.1 2.10.1", version())
run("/x", "2.10.1", "remove after updates"); row("remove after updates: nothing stays", not tree() and not listed(), (len(tree()), listed()))
print("EVERYTHING FINE" if not bad else f"{bad} NOT RIGHT"); sys.exit(bool(bad))
