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
bad = 0
for n in range(40):
    day = f"20{20 + n % 9}-1{n % 3}-{10 + n % 19}"; CAME.clear(); t = time.time(); said = tools.type_into("날짜", day); time.sleep(.3)
    ok = bool(CAME) and ("date", day) in CAME[-4:]; bad += not ok
    if not ok or n < 2: print(day, ok, said, CAME[-6:], f"{time.time() - t:.2f}")
print("dates wrong", bad, "of 40", flush=True); os._exit(0)
