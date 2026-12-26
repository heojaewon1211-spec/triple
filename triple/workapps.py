"""Design and coding programs: the keys that are quicker and surer than looking for small icons, where code
goes in whole, and how each editor opens a file at a line."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass

from .safety import BROWSERS
from glob import glob
from pathlib import Path

_JETBRAINS = {"idea64.exe", "pycharm64.exe", "webstorm64.exe", "phpstorm64.exe", "clion64.exe", "goland64.exe",
              "rider64.exe", "rubymine64.exe", "rustrover64.exe", "studio64.exe", "datagrip64.exe"}
_VSCODE = {"code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "vscodium.exe"}
# Editors that close brackets and indent by themselves: code typed key by key comes out wrong there.
CODE = _VSCODE | _JETBRAINS | {"devenv.exe", "notepad++.exe", "sublime_text.exe"}


# Programs that draw everything themselves: a key there only takes a tool, and nothing on the screen has to come up.
CANVAS = {"Figma", "Canva", "PowerPoint", "Photoshop", "Illustrator", "Photopea", "Excalidraw", "tldraw", "Miro", "Google Slides"}


@dataclass(frozen=True)
class WorkApp:
    name: str
    exes: frozenset
    keys: str
    site: str = ""  # as a web page: how the browser's title ends


APPS = [
    WorkApp("Figma", frozenset({"figma.exe"}), site=r"[-–—] Figma\b",
            keys="v move, f frame, r rectangle, o ellipse, l line, t text (then click and type), p pen, k scale, "
                 "Return edit the text or go inside, Escape out, ctrl+d duplicate, ctrl+g group, shift+a auto layout, "
                 "shift+1 show all, shift+2 show the selection, ctrl+slash any command by its name"),
    WorkApp("Canva", frozenset({"canva.exe"}), site=r"[-–—] Canva\b",
            keys="t text, r rectangle, l line, c circle, ctrl+d duplicate, ctrl+g group, slash search for anything, "
                 "Tab next element, arrows move the element, shift+arrows by more"),
    WorkApp("PowerPoint", frozenset({"powerpnt.exe"}),
            keys="ctrl+m new slide, ctrl+d duplicate, Tab next object, F2 edit its text, alt+F10 list of objects, "
                 "ctrl+g group, arrows move the object, F5 show from the start, shift+F5 from here. For words, new "
                 "slides and places edit_slides on the file is quicker and exact"),
    WorkApp("Photoshop", frozenset({"photoshop.exe"}),
            keys="v move, t type, b brush, m marquee, c crop, i eyedropper, ctrl+t transform (Return ends it), ctrl+j copy "
                 "the layer, ctrl+0 fit on screen, ctrl+f search any tool or command, bracketleft/bracketright brush size"),
    WorkApp("Illustrator", frozenset({"illustrator.exe"}),
            keys="v select, a direct select, p pen, t type, m rectangle, l ellipse, ctrl+g group, ctrl+0 fit on screen"),
    WorkApp("Photopea", frozenset(), site=r"\bPhotopea\b",
            keys="v move, t type, b brush, m marquee, c crop, alt+ctrl+t transform (Return ends it), ctrl+j copy the layer. As in Photoshop"),
    WorkApp("Excalidraw", frozenset(), site=r"\bExcalidraw\b",
            keys="v select, r rectangle, d diamond, o ellipse, a arrow, l line, p draw, t text (then click and type, Escape ends it), "
                 "ctrl+d duplicate, ctrl+g group, shift+1 show all"),
    WorkApp("tldraw", frozenset(), site=r"\btldraw\b",
            keys="v select, r rectangle, o ellipse, a arrow, l line, d draw, t text (then click and type, Escape ends it), n note, f frame, "
                 "ctrl+d duplicate, ctrl+g group, shift+1 show all"),
    WorkApp("Miro", frozenset({"miro.exe"}), site=r"[-–—|] Miro\b",
            keys="v select, t text, n sticky note, s shape, l line, p pen, f frame, ctrl+d duplicate, ctrl+g group, alt+1 show all"),
    WorkApp("Google Docs", frozenset(), site=r"[-–—] Google (?:Docs|문서)\b",
            keys="alt+slash any command by its name, ctrl+alt+1 heading, ctrl+alt+2 smaller heading, ctrl+shift+8 bullets, "
                 "ctrl+shift+7 numbers, ctrl+k link, ctrl+Return new page. Its page is drawn: click into it and use type_text"),
    WorkApp("Google Sheets", frozenset(), site=r"[-–—] Google (?:Sheets|스프레드시트)\b",
            keys="F2 edit the cell, ctrl+Home first cell, alt+slash any command by its name, ctrl+shift+v paste only the values. "
                 "type_text with tabs and new lines goes from cell to cell"),
    WorkApp("Google Slides", frozenset(), site=r"[-–—] Google (?:Slides|프레젠테이션)\b",
            keys="ctrl+m new slide, ctrl+d duplicate, Tab next object, Return edit its text, Escape out, alt+slash any command by its name"),
    WorkApp("VS Code", frozenset(_VSCODE),
            keys="ctrl+shift+p any command by its English name, ctrl+p open a file by name, ctrl+g go to a line, "
                 "ctrl+shift+f search everywhere, ctrl+grave terminal, F5 run, F12 definition, F2 rename, "
                 "shift+alt+f format, ctrl+slash comment, ctrl+shift+m problems, ctrl+s save"),
    WorkApp("JetBrains", frozenset(_JETBRAINS),
            keys="ctrl+shift+a any command by its name, ctrl+shift+n open a file by name, ctrl+g go to a line, "
                 "ctrl+shift+f search everywhere, alt+F12 terminal, shift+F10 run, shift+F9 debug, ctrl+b definition, "
                 "shift+F6 rename, ctrl+alt+l format, ctrl+slash comment"),
    WorkApp("Visual Studio", frozenset({"devenv.exe"}),
            keys="ctrl+q any command by its name, ctrl+t open a file or class by name, ctrl+g go to a line, "
                 "ctrl+shift+b build, F5 debug, ctrl+F5 run, F12 definition, ctrl+shift+f search everywhere, ctrl+s save"),
]


def exe_of(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].casefold()


def which(app: str, title: str = "") -> WorkApp | None:
    exe = exe_of(app)
    for a in APPS:
        if exe in a.exes or (a.site and exe in BROWSERS and re.search(a.site, title)):
            return a
    return None


# code goes in whole ------------------------------------------------------------------------------------
def goes_in_whole(app: str, text: str, focused: str = "", kind: str = "Edit") -> bool:
    """Code in a code editor: brackets, quotes and new lines. In its terminal it is typed."""
    return (exe_of(app) in CODE and kind in ("Edit", "Document", "Custom", "Pane")
            and not re.search(r"terminal|터미널|콘솔|console", focused, re.I) and bool(re.search(r"[\n\t(\[{'\"`<]", text)))


# open a file at a line ---------------------------------------------------------------------------------
def _editors() -> dict[str, list[str]]:
    local = os.environ.get("LOCALAPPDATA", "")
    roots = [r for r in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")) if r]
    found = {
        "vscode": [rf"{local}\Programs\Microsoft VS Code\Code.exe", *(rf"{r}\Microsoft VS Code\Code.exe" for r in roots)],
        "cursor": [rf"{local}\Programs\cursor\Cursor.exe", *(rf"{r}\cursor\Cursor.exe" for r in roots)],
        "notepad++": [rf"{r}\Notepad++\notepad++.exe" for r in roots],
        "visual studio": [rf"{r}\Microsoft Visual Studio\*\*\Common7\IDE\devenv.exe" for r in roots],
    }
    for name, exe in (("intellij", "idea64"), ("pycharm", "pycharm64"), ("webstorm", "webstorm64"), ("rider", "rider64"),
                      ("clion", "clion64"), ("goland", "goland64"), ("phpstorm", "phpstorm64"), ("android studio", "studio64")):
        found[name] = [rf"{local}\Programs\*\bin\{exe}.exe", *(rf"{r}\JetBrains\*\bin\{exe}.exe" for r in roots),
                       *(rf"{r}\Android\*\bin\{exe}.exe" for r in roots)]
    return found


_SAID = {"vs code": "vscode", "visual studio code": "vscode", "브이에스코드": "vscode", "비주얼 스튜디오 코드": "vscode",
         "코드": "vscode", "code": "vscode", "커서": "cursor", "파이참": "pycharm", "인텔리제이": "intellij", "idea": "intellij",
         "웹스톰": "webstorm", "비주얼 스튜디오": "visual studio", "비주얼스튜디오": "visual studio", "노트패드++": "notepad++",
         "안드로이드 스튜디오": "android studio"}


def find_editor(name: str = "", editors=None, there=None) -> tuple[str, str] | None:
    """(name, its program) of the editor asked for, or of the first one on this PC."""
    editors = editors or _editors()
    there = there or (lambda pattern: sorted(glob(pattern)))
    want = _SAID.get(name.strip().casefold(), name.strip().casefold())
    for known, places in editors.items():
        if want and known != want:
            continue
        for place in places:
            hits = there(place)
            if hits:
                return known, hits[-1]  # the newest version
    if want in ("", "vscode") and os.name == "nt":  # a portable one: its command stands beside it
        command = shutil.which("code")
        exe = Path(command).parent.parent / "Code.exe" if command else None
        if exe is not None and exe.is_file():
            return "vscode", str(exe)
    return None


def open_command(editor: str, exe: str, file: Path, line: int) -> list[str]:
    """The program itself with its arguments, never through a shell: a file name stays a file name."""
    path = str(file)
    if editor in ("vscode", "cursor"):
        return [exe, path] if file.is_dir() else [exe, "--goto", f"{path}:{line}"]
    if file.is_dir():
        if editor == "notepad++":
            raise ValueError("Notepad++ opens files, not folders")
        return [exe, path]
    if editor == "notepad++":
        return [exe, f"-n{line}", path]
    if editor == "visual studio":
        return [exe, "/Edit", path]
    return [exe, "--line", str(line), path]


def code_file(text: str) -> Path:
    """A file or folder that is there, on this PC. (Showing it in an editor changes nothing.)"""
    from .files import resolve

    text = str(text).strip().strip('"')
    if text.startswith(("\\\\", "//", "-", "/")) and os.name == "nt":
        raise ValueError(f"not a file on this PC: {text}")
    path = Path(os.path.expanduser(os.path.expandvars(text)))
    if not path.is_absolute():
        path = resolve(text)
    if not path.exists():
        raise ValueError(f"no such file: {path}")
    return path
