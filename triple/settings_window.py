"""The settings window (`triple config`, the tray's 설정, Start menu: Triple Settings).

Five tabs in the overlay's colours: 기본 (the switches most people change), 기억 (what Triple remembers),
예약 (scheduled tasks), 배운 작업 (tasks learned by being shown) and 기록 (recent tasks). Settings are saved
into config.toml in place, comments kept; the rest change at once. `triple config --file` still opens the
file itself for everything else.
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from .config import Config, default_config_path, load_config, open_config, save_settings
from .overlay import PALETTE
from .pc import is_slow

FONT = ("Malgun Gothic", 10)
FONT_BOLD = ("Malgun Gothic", 10, "bold")
FONT_TITLE = ("Malgun Gothic", 14, "bold")

# (setting, label, explanation); a switch each
SWITCHES = [
    ("live", "실제로 실행", "끄면 미리보기: 무엇을 할지 화면에 보여주기만 해요"),
    ("voice_speak_replies", "목소리로 대답", "Triple이 대답을 소리 내어 읽어요"),
    ("wake_gate", "호출어 먼저 확인", "\"트리플\"이 들렸을 때만 큰 음성 모델을 써요 (CPU 절약)"),
    ("mask_passwords", "비밀번호 칸 가리기", "Claude에게 보내는 화면에서 비밀번호 칸을 가려요"),
    ("mask_banks", "은행 창 가리기", "은행 창은 허락하기 전에는 Claude에게 안 보여요. 허락하면 10분 동안만 보여요"),
    ("confirm_final_presses", "되돌릴 수 없는 버튼 확인", "결제·보내기·게시·삭제·설치·해지·덮어쓰기는 하기 전에 화면에서 물어봐요"),
    ("early_actions", "말하는 중에 먼저 하기", "\"크롬 들어가서\"가 들리면 말이 끝나기 전에 바로 열어요"),
    ("live_sees", "라이브에서 화면 같이 보기", "라이브 중에 화면이 바뀌면 말할 때 화면도 함께 Claude에게 보내요. 한도를 조금 더 써요"),
    ("head_start", "Claude가 쓰는 중에 먼저 하기", "Claude가 할 일을 다 적기 전에 첫 단계부터 해요"),
    ("phone_asks", "폰에서 시키기", "연결한 폰의 Triple 앱에서 이 PC에 일을 시키고 사진과 파일을 보내요"),
    ("keep_repeated", "두 번 한 일은 바로 하기", "같은 말에 똑같이 두 번 한 일은 다음부터 Claude 없이 바로 해요"),
    ("fast_ears", "더 빨리 알아듣기", "작은 모델(약 133MB, 한 번 받음)이 앱과 사이트 이름을 말하는 도중에 알아들어요"),
    ("spoken_click", "말하는 중에 버튼 누르기", "화면에 있는 버튼 이름을 말하면 바로 눌러요. 되돌릴 수는 없어요. 결제·삭제·보내기는 안 눌러요"),
    ("tray", "알림 영역 아이콘", "작업 표시줄 오른쪽에 Triple 아이콘"),
    ("check_updates", "새 버전 알림", "하루 한 번 GitHub에서 새 버전을 확인해요"),
]


def _switch_values(cfg) -> dict:
    values = {key: bool(getattr(cfg, key)) for key, _, _ in SWITCHES}
    values["screen_watch"] = cfg.screen_watch_fps > 0
    values["edge_voice"] = cfg.voice_engine == "edge"
    values["slow_pc"] = is_slow(cfg)
    return values


def to_settings(values: dict, cfg) -> dict:
    """What the switches mean in config.toml (only what changed)."""
    out = {key: values[key] for key, _, _ in SWITCHES if values[key] != bool(getattr(cfg, key))}
    if values["screen_watch"] != (cfg.screen_watch_fps > 0):
        out["screen_watch_fps"] = 5.0 if values["screen_watch"] else 0.0
    if values["edge_voice"] != (cfg.voice_engine == "edge"):
        out["voice_engine"] = "edge" if values["edge_voice"] else "windows"
    if values["slow_pc"] != is_slow(cfg):
        out["slow_pc"] = "yes" if values["slow_pc"] else "no"
    return out


class SettingsWindow:
    def __init__(self, root: tk.Tk | None = None) -> None:
        from .memory import Memory

        self.memory = Memory()
        self.problem = ""  # what is wrong with config.toml: the window opens anyway and says so
        try:
            self.cfg = load_config()
        except Exception as exc:  # noqa: BLE001 - a mistake in the file must not keep the window shut
            self.cfg, self.problem = Config(), str(exc)
        self.root = root or tk.Tk()
        self.root.title("Triple 설정")
        self.root.geometry("700x600")
        self.root.configure(bg=PALETTE["ink"])
        self._style()
        tk.Label(self.root, text="Triple 설정", font=FONT_TITLE, bg=PALETTE["ink"], fg=PALETTE["paper"]
                 ).pack(anchor="w", padx=18, pady=(14, 6))
        if self.problem:
            tk.Label(self.root, text=f"설정 파일에 잘못된 곳이 있어 기본값을 보여줘요: {self.problem}\n"
                     "저장을 누르면 지금 파일을 config-old.toml로 남기고 새로 만들어요. 직접 고치려면 '설정 파일 열기'.",
                     font=("Malgun Gothic", 9), bg=PALETTE["ink"], fg=PALETTE["error"], justify="left",
                     wraplength=660).pack(anchor="w", padx=18, pady=(0, 6))
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._basic_tab()
        self._memory_tab()
        self._schedule_tab()
        self._skills_tab()
        self._history_tab()
        self._steps_tab()

    # look ------------------------------------------------------------------------------------------
    def _style(self) -> None:
        s = ttk.Style(self.root)
        s.theme_use("clam")
        p = PALETTE
        s.configure(".", background=p["ink"], foreground=p["paper"], font=FONT, fieldbackground=p["surface"],
                    bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"])
        s.configure("TNotebook", background=p["ink"], borderwidth=0)
        s.configure("TNotebook.Tab", background=p["surface"], foreground=p["muted"], padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", p["ink"])], foreground=[("selected", p["live"])])
        s.configure("TCheckbutton", background=p["ink"], foreground=p["paper"], font=FONT_BOLD)
        s.map("TCheckbutton", background=[("active", p["ink"])], indicatorcolor=[("selected", p["live"])])
        s.configure("TButton", background=p["surface"], foreground=p["paper"], padding=(10, 4))
        s.map("TButton", background=[("active", p["line"])])
        s.configure("Accent.TButton", background=p["live"], foreground=p["ink"], font=FONT_BOLD)
        s.map("Accent.TButton", background=[("active", p["done"])])
        s.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["paper"],
                    rowheight=26)
        s.configure("Treeview.Heading", background=p["line"], foreground=p["paper"], font=FONT_BOLD)
        s.map("Treeview", background=[("selected", p["line"])])
        s.configure("TEntry", foreground=p["paper"], insertcolor=p["paper"])

    def _frame(self, title: str) -> ttk.Frame:
        f = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(f, text=title)
        return f

    def _note(self, parent, text: str) -> None:
        tk.Label(parent, text=text, font=("Malgun Gothic", 9), bg=PALETTE["ink"], fg=PALETTE["muted"],
                 justify="left", wraplength=540).pack(anchor="w", pady=(0, 8))

    def _table(self, parent, columns: list[tuple[str, str, int]]) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=[c for c, _, _ in columns], show="headings", height=10)
        for col, title, width in columns:
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="w")
        tree.pack(fill="both", expand=True)
        return tree

    # 기본 ------------------------------------------------------------------------------------------
    def _basic_tab(self) -> None:
        f = self._frame("기본")
        self.vars = {k: tk.BooleanVar(value=v) for k, v in _switch_values(self.cfg).items()}
        rows = SWITCHES[:2] + [("edge_voice", "자연스러운 목소리", "Microsoft 신경망 목소리 (문장을 Microsoft로 보내요)"),
                               ("screen_watch", "화면 지켜보기", "일하는 동안 초당 5번 화면 변화를 기록해요 (CPU 약 1%)"),
                               ("slow_pc", "느린 PC에 맞추기", "프로그램이 늦게 떠도 더 오래 기다리고, 안 쓰는 것은 메모리에서 내려요")]
        rows += SWITCHES[2:]
        for key, label, explain in rows:
            row = ttk.Frame(f)
            row.pack(fill="x", pady=2)
            ttk.Checkbutton(row, text=label, variable=self.vars[key]).pack(side="left")
            tk.Label(row, text=explain, font=("Malgun Gothic", 9), bg=PALETTE["ink"], fg=PALETTE["muted"]
                     ).pack(side="left", padx=10)
        try:
            from . import autostart

            self.autostart = tk.BooleanVar(value=autostart.is_on())
            row = ttk.Frame(f)
            row.pack(fill="x", pady=2)
            ttk.Checkbutton(row, text="Windows 시작 시 켜기", variable=self.autostart).pack(side="left")
        except Exception:  # noqa: BLE001 - not on Windows
            self.autostart = None
        buttons = ttk.Frame(f)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="저장", style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(buttons, text="설정 파일 열기 (고급)", command=lambda: open_config()).pack(side="left", padx=8)
        self.status = tk.Label(f, text="", font=FONT, bg=PALETTE["ink"], fg=PALETTE["done"])
        self.status.pack(anchor="w", pady=(8, 0))

    def save(self) -> dict:
        values = {k: v.get() for k, v in self.vars.items()}
        changes = to_settings(values, self.cfg)
        try:
            if self.problem:
                path = default_config_path()
                os.replace(path, path.with_name("config-old.toml"))
                self.problem = ""
                save_settings(changes)
                self.cfg = load_config()
                changes = changes or {"repaired": True}
            elif changes:
                save_settings(changes)
                self.cfg = load_config()
            if self.autostart is not None:
                from . import autostart

                if autostart.is_on() != self.autostart.get():
                    autostart.set_on(self.autostart.get())
        except Exception as exc:  # noqa: BLE001 - say it, keep the window
            self.status.configure(text=f"저장하지 못했어요: {exc}", fg=PALETTE["error"])
            return {}
        self.status.configure(text="저장했어요. Triple을 다시 켜면 적용돼요." if changes else "바뀐 것이 없어요.",
                              fg=PALETTE["done"])
        return changes

    # 기억 ------------------------------------------------------------------------------------------
    def _memory_tab(self) -> None:
        f = self._frame("기억")
        self._note(f, "Triple이 기억하는 것 (이 PC에만 저장). \"트리플, 앞으로 메일은 지메일로 해\"처럼 말해도 기억해요. "
                      "비밀번호나 카드 번호는 저장하지 않아요.")
        self.facts = self._table(f, [("id", "#", 40), ("text", "내용", 440), ("at", "날짜", 140)])
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 0))
        self.fact_entry = ttk.Entry(row)
        self.fact_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="추가", command=self.add_fact).pack(side="left", padx=6)
        ttk.Button(row, text="선택 삭제", command=self.forget_fact).pack(side="left")
        self.refresh_facts()

    def refresh_facts(self) -> None:
        self.facts.delete(*self.facts.get_children())
        for fact in self.memory.facts():
            self.facts.insert("", "end", iid=str(fact["id"]), values=(fact["id"], fact["text"], fact["at"]))

    def add_fact(self) -> None:
        text = self.fact_entry.get().strip()
        if not text:
            return
        try:
            self.memory.remember(text)
        except ValueError as exc:
            messagebox.showwarning("Triple", str(exc), parent=self.root)
            return
        self.fact_entry.delete(0, "end")
        self.refresh_facts()

    def forget_fact(self) -> None:
        for iid in self.facts.selection():
            self.memory.forget(int(iid))
        self.refresh_facts()

    # 예약 ------------------------------------------------------------------------------------------
    def _schedule_tab(self) -> None:
        from .schedule import Schedules

        self.schedules = Schedules()
        f = self._frame("예약")
        self._note(f, "정한 시간에 Triple이 알아서 해요 (Windows 작업 스케줄러, 내 Claude 요금제 사용). "
                      "미리보기 예약은 할 일을 보여주기만 해요. 예: 매일 9시 / 평일 오전 8시 30분 / 내일 15:00")
        self.sched = self._table(f, [("id", "#", 40), ("when", "언제", 130), ("mode", "방식", 70), ("task", "할 일", 330)])
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(8, 0))
        self.when_entry = ttk.Entry(row, width=16)
        self.when_entry.pack(side="left")
        self.task_entry = ttk.Entry(row)
        self.task_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.sched_live = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="실제로", variable=self.sched_live).pack(side="left")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Button(row2, text="예약 추가", style="Accent.TButton", command=self.add_schedule).pack(side="left")
        ttk.Button(row2, text="선택 삭제", command=self.remove_schedule).pack(side="left", padx=6)
        self.refresh_schedules()

    def refresh_schedules(self) -> None:
        from .schedule import describe, status

        self.sched.delete(*self.sched.get_children())
        for x in self.schedules.all():
            self.sched.insert("", "end", iid=str(x["id"]), values=(
                x["id"], describe(x["when"]), status(x), x["task"]))

    def add_schedule(self) -> None:
        from .schedule import schedule_task

        try:
            schedule_task(self.when_entry.get(), self.task_entry.get(), live=self.sched_live.get(),
                          store=self.schedules)
        except (ValueError, RuntimeError) as exc:
            messagebox.showwarning("Triple", str(exc), parent=self.root)
            return
        self.when_entry.delete(0, "end")
        self.task_entry.delete(0, "end")
        self.refresh_schedules()

    def remove_schedule(self) -> None:
        from .schedule import cancel_schedule

        for iid in self.sched.selection():
            cancel_schedule(int(iid), store=self.schedules)
        self.refresh_schedules()

    # 배운 작업 ---------------------------------------------------------------------------------------
    def _skills_tab(self) -> None:
        from .learn import Skills

        self.skills = Skills()
        f = self._frame("배운 작업")
        self._note(f, "\"트리플, 보여줄게 배워\"라고 하고 직접 한 번 하면 Triple이 배워요 (끝: Ctrl+Alt+S). "
                      "\"트리플, 주간 보고 해줘\"처럼 이름으로 다시 시켜요. 비밀번호 칸에 친 것은 저장하지 않아요.")
        self.skill_list = self._table(f, [("name", "이름", 220), ("steps", "단계", 60), ("at", "배운 날", 150)])
        ttk.Button(f, text="선택 삭제", command=self.forget_skill).pack(anchor="w", pady=(8, 0))
        self.refresh_skills()

    def refresh_skills(self) -> None:
        self.skill_list.delete(*self.skill_list.get_children())
        for i, x in enumerate(self.skills.all()):
            self.skill_list.insert("", "end", iid=str(i), values=(x["name"], len(x["steps"]), x["at"]))

    def forget_skill(self) -> None:
        for iid in self.skill_list.selection():
            self.skills.remove(self.skill_list.item(iid, "values")[0])
        self.refresh_skills()

    # 기록 ------------------------------------------------------------------------------------------
    def _history_tab(self) -> None:
        f = self._frame("기록")
        self._note(f, "최근에 시킨 일 (최근 200개, 이 PC에만 저장). \"아까 그거 다시 해줘\"라고 하면 여기서 찾아요.")
        self.history = self._table(f, [("at", "언제", 120), ("request", "시킨 일", 260), ("result", "결과", 190)])
        ttk.Button(f, text="기록 모두 지우기", command=self.clear_history).pack(anchor="w", pady=(8, 0))
        self.refresh_history()

    def _steps_tab(self) -> None:
        from .steps import StepLog

        self.steplog = StepLog()
        f = self._frame("단계")
        self._note(f, "Triple이 실제로 한 일 하나하나 (이 PC에만 저장). 입력한 글은 글자 수만 남겨요. "
                      "중간에 실패했으면 \"아까 하던 거 이어서 해줘\"라고 하세요.")
        self.steps = self._table(f, [("at", "언제", 140), ("ok", "", 50), ("action", "동작", 100), ("what", "무엇", 170),
                                     ("result", "결과", 170)])
        self.trouble = ttk.Label(f, wraplength=620, justify="left")
        self.trouble.pack(anchor="w", pady=(8, 0))
        ttk.Button(f, text="모두 지우기", command=self.clear_steps).pack(anchor="w", pady=(8, 0))
        self.refresh_steps()

    def refresh_steps(self) -> None:
        self.steps.delete(*self.steps.get_children())
        for i, r in enumerate(reversed(self.steplog.all()[-300:])):
            self.steps.insert("", "end", iid=str(i), values=(r["at"], "됨" if r["ok"] else "실패", r["action"], r["what"],
                                                            r["result"]))

        rows = self.steplog.trouble()
        self.trouble.configure(text="실패가 많은 앱: " + ", ".join(f"{a} ({n}번 중 {bad}번)" for a, bad, n in rows)
                               if rows else "")

    def clear_steps(self) -> None:
        if messagebox.askyesno("Triple", "단계 기록을 모두 지울까요?", parent=self.root):
            self.steplog.clear()
            self.refresh_steps()

    def refresh_history(self) -> None:
        self.history.delete(*self.history.get_children())
        for i, t in enumerate(reversed(self.memory.tasks())):
            self.history.insert("", "end", iid=str(i), values=(t["at"], t["request"], t["result"]))

    def clear_history(self) -> None:
        if messagebox.askyesno("Triple", "최근 작업 기록을 모두 지울까요?", parent=self.root):
            self.memory.clear_tasks()
            self.refresh_history()

    def run(self) -> None:
        self.root.lift()  # opened from the tray or the Claude app: not behind their window
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()
        self.root.mainloop()


def open_window() -> int:
    """`triple config`: the window; the file itself when there is no display or no tkinter."""
    try:
        SettingsWindow().run()
    except tk.TclError:
        path = open_config()
        print(f"[triple] settings: {path}")
    return 0


__all__ = ["SettingsWindow", "open_window", "to_settings", "default_config_path"]
