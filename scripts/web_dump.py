"""For a look only: what UI Automation says about the parts of a page in Chrome."""
import sys, time, subprocess, threading, http.server, ctypes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import chrome_check as cc
PAGE = cc.HEAD % "덤프" + """<input aria-label="가입력"><textarea aria-label="가영역"></textarea><input type=search aria-label="가찾기"><input type=email aria-label="가메일">
<div contenteditable role=textbox aria-label="나역할" style="border:1px solid;min-height:30px"></div>
<div contenteditable aria-label="나없음" style="border:1px solid;min-height:30px"></div>
<div contenteditable role=textbox aria-multiline=true aria-label="나여러줄" style="border:1px solid;min-height:30px"><p>있던 글</p></div>
<div contenteditable=plaintext-only aria-label="나평문" style="border:1px solid;min-height:30px"></div>
<input type=date aria-label="다날짜"><input type=range aria-label="다소리" min=0 max=100 value=20><input type=number aria-label="다수" value=1>
<select aria-label="라과일"><option>사과<option>배<option>포도</select>
<div onclick="did('div',1)" style="cursor:pointer;background:#cde">마카드</div><span>마글자</span>
<div role=button tabindex=0 onclick="did('rb')">바역할버튼</div><details><summary>바접힘</summary>속글</details><button disabled>바못누름</button>
<div role=switch aria-checked=false tabindex=0 onclick="did('sw')">바스위치</div>"""
class Site(cc.Site):
    def do_GET(self):
        if self.path == "/dump":
            b = PAGE.encode(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
        else: super().do_GET()
def main():
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    cc.as_used_before()
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site); threading.Thread(target=s.serve_forever, daemon=True).start()
    from triple.apps import registered
    from triple.uia import make_uia
    import uiautomation as auto
    subprocess.Popen([registered("chrome.exe"), f"http://127.0.0.1:{s.server_port}/dump"])
    cc.until(lambda: "덤프" in cc.title(), 20)
    uia = make_uia(); t = time.perf_counter()
    cc.until(lambda: uia.elements_named("바스위치"), 20); print("seen after", time.perf_counter() - t)
    P = auto.PropertyId
    props = [n for n in dir(P) if n.endswith("Property") and ("Is" == n[:2] and "Pattern" in n)]
    def show(e):
        c = e.handle
        got = {}
        for n in ("AriaRoleProperty","AriaPropertiesProperty","ClassNameProperty","LocalizedControlTypeProperty","AutomationIdProperty","FrameworkIdProperty","IsKeyboardFocusableProperty","IsEnabledProperty","ValueIsReadOnlyProperty","ValueValueProperty","LegacyIAccessibleRoleProperty","LegacyIAccessibleStateProperty","LegacyIAccessibleDefaultActionProperty","ItemTypeProperty","FullDescriptionProperty"):
            try: got[n[:-8]] = c.GetPropertyValue(getattr(P, n))
            except Exception as x: got[n[:-8]] = "?" + type(x).__name__
        pats = []
        for n in props:
            try:
                if c.GetPropertyValue(getattr(P, n)): pats.append(n[2:-24] if n.endswith("PatternAvailableProperty") else n)
            except Exception: pass
        kids = []
        try: kids = [(k.ControlTypeName, k.Name[:20]) for k in c.GetChildren()[:5]]
        except Exception: pass
        print(f"{e.name[:20]!r} {e.kind} {e.rect} {got} patterns={pats} kids={kids}", flush=True)
    for e in uia.elements_in_foreground(max_elements=4000):
        if e.name[:1] in "가나다라마바사배포" : show(e)
    print("-- raw options, closed")
    core = uia._core()
    def raw(name, root):
        cond = core.CreatePropertyConditionEx(P.NameProperty, name, 3)
        f = root.Element.FindAll(7, cond)
        for i in range(f.Length):
            e = f.GetElement(i); r = e.CurrentBoundingRectangle
            print("  ", name, e.CurrentName, e.CurrentControlType, (r.left, r.top, r.right, r.bottom), "off", e.CurrentIsOffscreen, "hwnd", e.CurrentNativeWindowHandle)
        return [auto.Control.CreateControlFromElement(f.GetElement(i)) for i in range(f.Length)]
    front = auto.GetForegroundControl()
    raw("포도", front)
    box = uia.elements_named("라과일")
    print("box", [(b.name, b.kind) for b in box]); print("invoke", uia.invoke(box[0])); time.sleep(1)
    print("-- open: in front window"); got = raw("포도", front)
    print("-- windows"); 
    for w in auto.GetRootControl().GetChildren(): print("  ", w.ControlTypeName, w.ClassName, repr(w.Name[:40]), w.BoundingRectangle, w.ProcessId)
    raw("포도", auto.GetRootControl())
    for c in got:
        for p in ("GetSelectionItemPattern","GetInvokePattern","GetLegacyIAccessiblePattern","GetScrollItemPattern"):
            try: print("   ", p, bool(getattr(c, p)()))
            except Exception as x: print("   ", p, type(x).__name__)
    from triple.screen import Screen
    from triple.apps import registered
    # programs: two ways to list them
    t = time.perf_counter()
    from triple.apps import _start_apps
    a = _start_apps(); print("powershell", len(a), round(time.perf_counter() - t, 2), list(a.items())[:60])
    import comtypes.client
    for _ in range(3):
        t = time.perf_counter()
        items = comtypes.client.CreateObject("Shell.Application").NameSpace("shell:AppsFolder").Items()
        b = {}
        for i in range(items.Count):
            it = items.Item(i); b[it.Name] = it.Path
        print("com", len(b), round(time.perf_counter() - t, 2), {k: (a.get(k), v) for k, v in b.items() if a.get(k) != v}, set(a) - set(b))
main()
