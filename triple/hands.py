"""What Triple's own window does at once, without Claude.

An answer from Claude takes seconds, the work itself a fraction of one. So a simple sentence ("메모장 열어줘") is done
here (triple.reflex), and a task Claude has done once can be kept: the steps it took, by name, done again the next time
the same words come. Nothing here asks the user: a press that pays, deletes or sends goes to Claude, with its card.
"""

from __future__ import annotations

import json
import re

from .memory import looks_secret
from .overlay import BaseOverlay

# Tools that mean the same the next time: they name what they act on. A point on the screen does not.
SAME_AGAIN = {"open_app": ("name",), "press_element": ("text",), "type_into": ("field", "text"), "type_text": ("text",),
              "press_key": ("keys",), "open_shortcut": ("name",), "use_window": ("title",), "wait_until": ("text",),
              "wait": ()}
_ONLY_LOOKS = {"screenshot", "zoom", "list_elements", "find_element", "note_task", "show_status", "task_steps",
               "recent_changes", "wait_for_change", "recall", "speak", "list_skills", "past_tasks"}
_FAILED = ("Blocked", "Error", "The user", "Dry run", "Guide mode", "Stopped", "Background mode", "No ", "More than one",
           "Accessibility", "That is a password")
# These want an answer, not only the doing.
_ASKS = re.compile(r"\?|뭐|무엇|무슨|어때|언제|어디|누구|왜|얼마|몇|알려|설명|요약|정리해서 말|읽어|찾아|비교|확인|봐줘|보여|추천|골라")
MOST_STEPS = 20


def _name(tool: str) -> str:
    return tool.rsplit("__", 1)[-1]


def steps_to_keep(request: str, calls: list[tuple[str, dict, bool | None, str]]) -> list[dict]:
    """The steps of a task Claude just did that can be done again without it, [] when it is not that kind of task.
    `calls`: (tool, what it was given, whether it went well (None: not known), its answer)."""
    if _ASKS.search(request) or looks_secret(request):
        return []
    steps: list[dict] = []
    for tool, given, ok, said in calls:
        tool = _name(tool)
        if tool in _ONLY_LOOKS:
            continue
        failed = ok is not True or said.startswith(_FAILED)
        if tool == "do_steps":
            if failed or "were not done" in said or not isinstance(given.get("steps"), list):
                return []
            parts = [({k: v for k, v in s.items() if k not in ("action", "expect")}, str(s.get("action")))
                     for s in given["steps"] if isinstance(s, dict)]
        elif tool not in SAME_AGAIN:
            return []
        elif failed:
            continue  # Claude found another way after it
        else:
            parts = [(dict(given), tool)]
        for what, name in parts:
            if name == "wait_for_change":
                continue
            need = SAME_AGAIN.get(name)
            if need is None or any(not str(what.get(k, "")).strip() for k in need) or looks_secret(json.dumps(
                    what, ensure_ascii=False)):
                return []
            steps.append({"action": "tool", "tool": name, "given": what})
    doing = [s for s in steps if s["tool"] not in ("wait", "wait_until", "use_window")]
    return steps if doing and len(steps) <= MOST_STEPS else []


class NoCards(BaseOverlay):
    """Shows nothing (Claude's tools have the bar) and answers no question: what needs one is Claude's."""

    interactive = False

    def __init__(self) -> None:
        self.asked = False

    def status(self, text: str) -> None: ...

    def confirm(self, *args, **kwargs) -> bool:
        self.asked = True
        return False


class Hands:
    def __init__(self, reflex, overlay: NoCards) -> None:
        self._reflex, self._overlay = reflex, overlay

    def knows(self, text: str, goes_on: bool) -> bool:
        """Can this whole sentence be done here? In a talk that goes on, one bare word ("올려줘") is Claude's:
        it knows what the talk is about."""
        if goes_on and " " not in text.strip():
            return False
        return self._reflex.plan(text) is not None

    def do(self, text: str) -> str | None:
        """As triple.reflex: what was done, a Handoff for Claude, or None when nothing happened."""
        from .reflex import Handoff

        self._overlay.asked = False
        self._reflex.direct.rt.guard.reset()  # the Enter that sent this is not the user taking over
        done = self._reflex(text)
        if self._overlay.asked and not isinstance(done, Handoff):
            return Handoff(f"{text}\n(Triple did what it could and stopped before a step that needs the user's OK: "
                           f"{done}. Look at the screen and do only what is left; the card will ask.)")
        return done

    def close(self) -> None:
        self._reflex.direct.close()


def make_hands(cfg, mode_file) -> Hands | None:
    """For the mode 실제 조작 only: Triple's window asks for nothing in the preview."""
    import sys

    if sys.platform != "win32":
        return None
    from .config import fastest
    from .direct import DirectTools, build_default_runtime
    from .reflex import Reflex

    overlay = NoCards()

    def runtime(c):
        rt = build_default_runtime(c.with_overrides(overlay=False))
        rt.overlay = overlay
        return rt

    direct = DirectTools(fastest(cfg).with_overrides(live=True), runtime, mode_file=mode_file)
    direct.follow_monitors = False
    w, h = direct.rt.screen.geometry.shot_size
    direct.apps.load()
    return Hands(Reflex(direct, (w / 2, h / 2)), overlay)
