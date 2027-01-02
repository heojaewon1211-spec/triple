"""A learned task once for every row of a list in Excel, without Claude (2.10.0).

The blanks of the task ({이름}, {날짜}) are the columns of the list. One card before it begins says what goes where and how many rows there are; sending, paying and deleting
are asked about in every row as always. What was done is written down row by row, so a row is never done twice: not after a stop, not when the list is begun again tomorrow.
Only a fingerprint of each row is kept, not what stands in it.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import default_config_path
from .filelock import locked, read_json, write_json

MOST_ROWS, _KEEP, _HEADER_WITHIN = 500, 30, 10


def rows_path() -> Path:
    return default_config_path().with_name("rows.json")


@dataclass
class Row:
    number: int  # as Excel counts
    values: dict
    mark: str

    @property
    def label(self) -> str:
        return next(iter(self.values.values()), "")[:30]


@dataclass
class Job:
    skill: dict
    path: Path
    columns: dict  # blank: what stands above its column, or its letter
    rows: list[Row] = field(default_factory=list)
    twice: list[int] = field(default_factory=list)
    lacking: list[tuple[int, str]] = field(default_factory=list)

    @property
    def key(self) -> str:
        return hashlib.sha256(f"{self.skill['name'].casefold()}|{str(self.path).casefold()}".encode()).hexdigest()[:24]


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", str(text)).casefold()


def _number(letters: str) -> int:
    n = 0
    for c in letters.upper():
        n = n * 26 + ord(c) - 64
    return n


def _named(blank: str, want: str, header: list[str]) -> int | None:
    """Which column (from 0) is meant; None for none, ValueError for several."""
    want = want or blank
    plain = [_squash(h) for h in header]
    for hits in ([i for i, h in enumerate(plain) if h and h == _squash(want)], [i for i, h in enumerate(plain) if h and (_squash(want) in h or h in _squash(want)) and min(len(h), len(_squash(want))) >= 2]):
        if len(hits) > 1:
            raise ValueError(f"more than one column may be {blank!r}: {', '.join(header[i] for i in hits)}; say which in columns")
        if hits:
            return hits[0]
    return None


def _wanted(said: str) -> tuple[int, int]:
    said = re.sub(r"\s", "", said).replace("~", "-")
    hit = re.fullmatch(r"(\d+)(?:(-)(\d*))?", said) if said else None
    if said and not hit:
        raise ValueError(f"which rows? {said!r}: 5-20, 7 or 3- for example, as Excel counts them")
    if not hit:
        return 1, 10 ** 9
    return int(hit[1]), (int(hit[3]) if hit[3] else 10 ** 9) if hit[2] else int(hit[1])


def plan(skill: dict, path: Path, table: list[list[str]], columns: dict | None = None, rows: str = "") -> Job:
    """What would be done, row by row. ValueError, in words, where it is not clear."""
    blanks, columns = list(skill.get("blanks") or {}), {str(k): str(v).strip() for k, v in (columns or {}).items()}
    if not blanks:
        raise ValueError(f"{skill['name']!r} has no blanks: every row would be the same. Make one of what differs first (set_blank)")
    odd = [c for c in columns if c not in blanks]
    if odd:
        raise ValueError(f"no blank {', '.join(odd)}; there are {', '.join(blanks)}")
    letters = {b: _number(c) - 1 for b, c in columns.items() if re.fullmatch(r"[A-Za-z]{1,2}", c)}
    where, top = None, 0
    for n, header in enumerate(table[:_HEADER_WITHIN], 1):  # a title may stand above it
        found = {b: letters[b] if b in letters else _named(b, columns.get(b, ""), header) for b in blanks}
        if None not in found.values() and len(letters) < len(blanks):
            where, top = found, n
            break
    first, last = _wanted(rows)
    if where is None:
        if len(letters) < len(blanks):
            head = next((r for r in table if sum(bool(c.strip()) for c in r) >= 2), table[0] if table else [])
            raise ValueError(f"no column for {', '.join(b for b in blanks if b not in letters)} in {path.name}; above the columns stands: {' | '.join(c for c in head if c.strip())[:300]}. Say which in columns, by that name or its letter")
        if not rows:
            raise ValueError("say in rows where the list begins (2- when names stand above it)")
        where = letters
    if len(set(where.values())) < len(where):
        raise ValueError("two blanks would get the same column; say which in columns")
    above = table[top - 1] if top else []
    job = Job(skill, path, {b: (above[i] if i < len(above) and above[i].strip() else chr(65 + i) if i < 26 else str(i + 1)) for b, i in where.items()})
    seen = set()
    for n, r in enumerate(table, 1):
        if n <= top or not first <= n <= last:
            continue
        values = {b: " ".join(r[i].split()) if i < len(r) else "" for b, i in where.items()}
        if not any(values.values()):
            continue
        empty = next((b for b, v in values.items() if not v), "")
        if empty:
            job.lacking.append((n, empty))
            continue
        mark = hashlib.sha256("\x1f".join(f"{b}={values[b]}" for b in sorted(values)).encode()).hexdigest()[:24]
        if mark in seen:
            job.twice.append(n)
            continue
        seen.add(mark)
        job.rows.append(Row(n, values, mark))
    if not job.rows:
        raise ValueError(f"no row to do in {path.name}" + (f" (row {job.lacking[0][0]} has nothing for {job.lacking[0][1]})" if job.lacking else ""))
    if len(job.rows) > MOST_ROWS:
        raise ValueError(f"{len(job.rows)} rows: at most {MOST_ROWS} at once; say which in rows")
    return job


class Done:
    """What was done of which list. {"key": {"at", "done": {mark: when}, "doing": {"mark", "row", "step", "sure"}}}"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or rows_path()

    def of(self, job: Job) -> dict:
        kept = read_json(self.path, {}).get(job.key) or {}
        return {"done": dict(kept.get("done") or {}), "doing": kept.get("doing")}

    def _change(self, job: Job, change) -> None:
        with locked(self.path):
            every = read_json(self.path, {})
            its = every.pop(job.key, None) or {"done": {}, "doing": None}
            change(its)
            its["at"] = time.time()
            every[job.key] = its
            write_json(self.path, dict(sorted(every.items(), key=lambda x: x[1].get("at", 0))[-_KEEP:]), None)

    def step(self, job: Job, row: Row, step: int, sure: bool) -> None:
        """`sure`: this step has not been done. Otherwise it was begun, and nobody knows."""
        self._change(job, lambda its: its.update(doing={"mark": row.mark, "row": row.number, "step": step, "sure": sure}))

    def finish(self, job: Job, row: Row) -> None:
        self._change(job, lambda its: (its["done"].update({row.mark: time.strftime("%Y-%m-%d %H:%M")}), its.update(doing=None)))

    def forget(self, job: Job) -> None:
        self._change(job, lambda its: its.update(done={}, doing=None))


def card(job: Job, todo: list[Row], before: int, asks: bool = True) -> str:
    shown = [f"“{job.skill['name']}”을(를) 명단 {len(todo)}줄에 할까요?", f"{job.path.name}: " + ", ".join(f"{b} ← {c}" if _squash(b) != _squash(c) else b for b, c in job.columns.items())]
    for row in todo[:2]:
        shown.append(f"{row.number}번째 줄: " + ", ".join(v[:24] for v in row.values.values()))
    if len(todo) > 2:
        shown.append(f"… {todo[-1].number}번째 줄까지")
    left = [f"이미 한 {before}줄" if before else "", f"똑같은 {len(job.twice)}줄" if job.twice else "", f"칸이 빈 {len(job.lacking)}줄" if job.lacking else ""]
    if any(left):
        shown.append("건너뛰는 줄: " + ", ".join(filter(None, left)))
    if asks:
        shown.append("보내기·결제·삭제는 줄마다 다시 물어봐요")
    return "\n".join(shown)


_FILE = r"(?P<file>\S.{0,59}?\.(?:xlsx|xlsm|xls|csv|tsv))"
_EACH = r"(?:한\s?(?:줄|명|사람|행)씩|(?:줄|행|사람|명)\s?마다|모두에게|전부에게|줄대로|명단대로)"
_DO = r"(?:\s*(?:해|실행해|돌려|진행해|시작해|이어서\s*해))?(?:\s?(?:줘요?|주세요|봐))?"
_LIST = rf"{_FILE}\s?(?:의|에\s?있는|로|으로|에서)?\s*(?:명단(?:을|으로)?\s*)?{_EACH}"


def asked(said: str, names: list[str]) -> tuple[str, str] | None:
    """(the learned task, the file) in "명단.xlsx 줄마다 초대 문자 해줘", for a task there is; None for anything else."""
    said = " ".join(said.split()).strip(".!~ ")
    for name in sorted(names, key=len, reverse=True):
        it = r"\s*".join(map(re.escape, re.sub(r"\s", "", name))) + r"(?:을|를)?"
        hit = re.match(rf"{_LIST}\s+{it}{_DO}$", said, re.I) or re.match(rf"{it}\s+{_LIST}{_DO}$", said, re.I)
        if hit:
            return name, hit["file"]
    return None
