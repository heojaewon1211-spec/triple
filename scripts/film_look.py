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
elif WHAT == "slides":
    from triple import slides
    docs = Path.home() / "Documents"; docs.mkdir(exist_ok=True)
    slides.write(slides.plan("문서/신메뉴.pptx", [{"add": "title", "title": "겨울 신메뉴", "body": ["동네 빵집"]}, {"add": "content", "title": "딸기 케이크", "body": ["하나", "둘"]}]))
    print("opened:", tools.open_folder("문서/신메뉴.pptx")); time.sleep(25)
    f.front(60, 20, 1800, 1000); time.sleep(3); seen("impress")
    tools.press_key("F5"); time.sleep(6); seen("show", False)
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
