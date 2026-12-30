import re, sys
from pathlib import Path
src = Path(__file__).with_name("eval_hundred.py").read_text(encoding="utf-8").split("\ntry: globals()")[0]
sys.argv = ["x", "none"]
exec(compile(src, "hundred", "exec"))
from triple.onpage import fit
PAGES.update({"/web": WEB, "/join": JOIN}); url = serve(); chrome(url + "/join"); front("회원 정보"); time.sleep(3)
W = "이름 김민수, 휴대폰 번호 010-1234-5678, 남, 직업 회사원으로 채워줘"
page, own = tools._of_the_page(tools._with_states())
print("title", title(), "page", len(page), "own", len(own))
for e in page or own: print("  ", e.kind, repr(e.name), e.rect, e.state, "enabled", e.enabled, "hidden", e.hidden)
extra = tools.uia.fields_out_of_sight(); print("out of sight", [(e.kind, e.name) for e in extra])
print("fit", [(s[0], getattr(s[1], "name", s[1]), *s[2:]) for s in fit(W, page + extra) or []])
CAME.clear(); print("ask", ask(W)); time.sleep(1); print(CAME)
for part in ("이름 김민수로 채워줘", "휴대폰 번호 010-1234-5678로 채워줘", "성별 남으로 채워줘", "직업 회사원으로 채워줘"):
    CAME.clear(); print(part, ask(part)); time.sleep(.5); print("   ", CAME)
subprocess.Popen([str(Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"), f"--user-data-dir={os.environ['TEMP']}\\eval", url + "/web"]); front("칸 모음"); time.sleep(2)
el = [e for e in tools._matches("날짜")][0]
print(el.kind, el.rect, [(e.name, e.kind, m) for e, m in tools.uia.parts(el)], repr(tools.uia.value_of(el)))
LOG = []
def spy(o, n):
    f = getattr(o, n)
    def w(*a, **k):
        r = f(*a, **k); LOG.append((n, [getattr(x, "kind", x) for x in a][:3], (r if isinstance(r, (str, bool, int, float, type(None))) else [(getattr(x, "kind", x), getattr(x, "name", "")) for x in r][:5] if isinstance(r, list) else getattr(r, "kind", "?")))); return r
    setattr(o, n, w)
for n in ("set_value", "parts", "number_of", "focus", "set_number", "invoke", "after_set", "value_of"):
    if hasattr(tools.uia, n): spy(tools.uia, n)
for n in ("_pick", "_type_there", "_set_there", "_type_parts", "_choose"): 
    if hasattr(tools, n): spy(tools, n)
for n in range(4):
    LOG.clear(); day = f"20{20 + n % 9}-1{n % 3}-{10 + n % 19}"; CAME.clear(); said = tools.type_into("날짜", day); time.sleep(.5)
    print(n, day, said, LOG)
bad = 0
for n in range(80):
    LOG.clear(); day = f"20{20 + n % 9}-1{n % 3}-{10 + n % 19}"; CAME.clear(); t = time.time(); said = tools.type_into("날짜", day); time.sleep(.3)
    ok = bool(CAME) and ("date", day) in CAME[-4:]; bad += not ok
    if not ok: print("BAD", n, day, said[:90], CAME, [x for x in LOG if x[0] != "value_of" or x[2] != "x"][-14:])
print("dates wrong", bad, "of 80", flush=True); os._exit(0)
