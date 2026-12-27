"""What there is on GitHub's Windows for the new scenes: a slide program, a design page, a code editor. Pictures go to the log."""
import base64, io, os, subprocess, sys, time
from pathlib import Path
WHAT = sys.argv[1]; sys.argv[1:] = ["look"]
import film_pc as f
from triple.config import Config
from triple.direct import DirectTools, build_default_runtime

def pic(name):
    from PIL import ImageGrab
    b = io.BytesIO(); ImageGrab.grab().convert("RGB").save(b, "JPEG", quality=82)
    print(f"BEGIN-PIC {name}"); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 8000): print(t[i:i + 8000])
    print("END-PIC", flush=True)
f.set_size()
f.ctypes.windll.shcore.SetProcessDpiAwareness(2)
f.desktop()
tools = DirectTools(Config(live=True, overlay=False), build_default_runtime)
tools.rt.overlay.confirm = lambda *a, **k: True
def seen(name, elements=True):
    pic(name); print("title:", f.title())
    if elements: print("EL", name, " | ".join(tools.list_elements().split("\n"))[:6000], flush=True)
if WHAT == "design":
    for name, url in (("tldraw", "https://www.tldraw.com/"), ("polotno", "https://studio.polotno.com/"), ("excalidraw", "https://excalidraw.com/"), ("photopea", "https://www.photopea.com/")):
        f.edge(f"--app={url}", f"--user-data-dir={os.environ['TEMP']}\\look-{name}"); time.sleep(16)
        f.front(60, 20, 1800, 1000); time.sleep(3); seen(name)
        if name == "tldraw":
            print(tools.do_steps([{"action": "press_key", "keys": "r"}, {"action": "drag", "x0": 600, "y0": 300, "x1": 900, "y1": 600}])); time.sleep(1); seen("tldraw-drawn")
elif WHAT == "polotno":
    import shutil
    shutil.copy(Path(__file__).parent / "film" / "cake.png", Path.home() / "Downloads" / "딸기케이크.png")
    f.edge("--app=https://studio.polotno.com/", f"--user-data-dir={os.environ['TEMP']}\\look-p"); time.sleep(16)
    f.front(20, 10, 1880, 1012); time.sleep(3)
    def step(name, *steps):
        for s in steps:
            how, *given = s
            try: print("STEP", name, how, given, "->", str(getattr(tools, how)(*given))[:200].replace("\n", " / "), flush=True)
            except Exception as exc: print("STEP", name, how, exc)
            time.sleep(0.8)
        time.sleep(1.2); seen(name)
    step("q1-colour", ("press_element", "Background"), ("click", 211, 165))
    step("q2-escape", ("press_key", "Escape"), ("press_element", "Text"), ("press_element", "Add a heading"))
    step("q3-typed", ("click", 1267, 605, "left", 2), ("press_key", "ctrl+a"), ("type_text", "딸기 케이크"))
    step("q4-out", ("press_key", "Escape"))
    step("q5-font", ("press_element", "Font family"))
    step("q6-uploads", ("press_key", "Escape"), ("press_element", "Assets"), ("press_element", "Uploads"))
    step("q7-dialog", ("press_element", "Upload"))
    print("front now:", f.title())
    step("q8-picture", ("type_text", str(Path.home() / "Downloads" / "딸기케이크.png")), ("press_key", "Return"))
    time.sleep(4); seen("q9-uploaded")
    step("q10-shapes", ("press_element", "Library"), ("press_element", "Shapes"))
    step("q11-drag", ("drag", 1267, 605, 1267, 420))
elif WHAT == "slides":
    from triple import slides
    docs = Path.home() / "Documents"; docs.mkdir(exist_ok=True)
    slides.write(slides.plan("문서/신메뉴.pptx", [{"add": "title", "title": "겨울 신메뉴", "body": ["동네 빵집"]}, {"add": "content", "title": "딸기 케이크", "body": ["하나", "둘"]}]))
    print("opened:", tools.open_folder("문서/신메뉴.pptx")); time.sleep(25)
    f.front(60, 20, 1800, 1000); time.sleep(3); seen("impress")
    tools.press_key("F5"); time.sleep(6); seen("show", False)
elif WHAT == "terminal":
    import film_code
    where = Path.home() / "Documents" / "빵집 주문"
    film_code.setup(where)
    print("folder:", tools.open_code(str(where / "order.py"), 1, "vscode")[:80]); time.sleep(12)
    def now(what):
        el = tools._focused(); print("FOCUS", what, None if el is None else (el.name[:120], el.kind, getattr(el, "auto_id", "")), flush=True)
    now("editor"); time.sleep(1); now("editor again")
    print(tools.press_key("ctrl+`")); time.sleep(6); now("terminal"); 
    print(tools.type_text("echo one\n")); time.sleep(2); now("after the first"); pic("t1")
    print(tools.type_text("echo two\n")); time.sleep(2); now("after the second"); pic("t2")
    for _ in range(3): time.sleep(1); now("later")
    print(tools.type_text("echo three\n")); time.sleep(2); pic("t3")
    print(tools.open_code(str(where / "order.py"), 3, "vscode")[:60]); time.sleep(1.5); now("editor, back")
    print(tools.press_key("ctrl+`")); time.sleep(1); now("terminal, back")
else:
    from triple import workapps
    print("editor there:", workapps.find_editor("vscode"))
    p = Path.home() / "Documents" / "bakery"; p.mkdir(parents=True, exist_ok=True)
    (p / "price.py").write_text("def total(items):\n    won = 0\n    for name, price, count in items:\n        won += price\n    return won\n", encoding="utf-8")
    user = Path(os.environ["APPDATA"]) / "Code" / "User"; user.mkdir(parents=True, exist_ok=True)
    (user / "settings.json").write_text('{"security.workspace.trust.enabled": false, "workbench.startupEditor": "none", "telemetry.telemetryLevel": "off", "update.mode": "none", "chat.disableAIFeatures": true, "editor.fontSize": 20, "editor.minimap.enabled": false}', encoding="utf-8")
    print("folder:", tools.open_code(str(p), 1, "vscode")); time.sleep(12)
    print("file:", tools.open_code(str(p / "price.py"), 4, "vscode")); time.sleep(4)
    f.front(60, 20, 1800, 1000); time.sleep(3); seen("code")
    tools.press_key("ctrl+`"); time.sleep(6); tools.type_text("python -m pytest -q\n"); time.sleep(6); seen("terminal", False)
os._exit(0)
