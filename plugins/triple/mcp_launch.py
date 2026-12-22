"""Starts Triple's MCP server on the Python that has Triple installed.

The plugin's `.mcp.json` runs this file with `py -3 -I`. Triple is often installed only in a `.venv`, and
`py -3` alone would then fail with "No module named triple". This launcher looks, in order, at:

1. TRIPLE_PYTHON, if it is set (a path to a python executable);
2. `.venv` in the project folder (CLAUDE_PROJECT_DIR, then the current folder);
3. `.venv` in the repository this plugin came from (two folders above this file);
4. the Pythons that ran Triple before, last used first (%APPDATA%\\triple\\python.txt, see triple/where.py);
5. the Python running this file.

The first one that can `import triple` runs `python -I -m triple <args>`, with this process's stdin and
stdout, so the MCP client talks to it directly. Only the standard library is used here.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def venv_python(folder: str | Path) -> Path | None:
    venv = Path(folder) / ".venv"
    for exe in (venv / "Scripts" / "python.exe", venv / "bin" / "python"):
        if exe.is_file():
            return exe
    return None


def known_pythons() -> list[str]:
    base = os.environ.get("APPDATA")
    if not base:
        return []
    try:
        lines = (Path(base) / "triple" / "python.txt").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [line.strip() for line in lines if line.strip() and Path(line.strip()).is_file()]


def candidates() -> list[str]:
    found: list[str] = []
    chosen = os.environ.get("TRIPLE_PYTHON", "").strip()
    if chosen:
        found.append(chosen)
    folders = [os.environ.get("CLAUDE_PROJECT_DIR", ""), os.getcwd(), str(Path(__file__).resolve().parents[2])]
    for folder in folders:
        exe = venv_python(folder) if folder else None
        if exe:
            found.append(str(exe))
    found += known_pythons()
    found.append(sys.executable)
    unique: list[str] = []
    for one in found:
        if one not in unique:
            unique.append(one)
    return unique


def has_triple(python: str) -> bool:
    try:
        r = subprocess.run([python, "-I", "-c", "import triple"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def main() -> int:
    tried = candidates()
    for python in tried:
        if has_triple(python):
            return subprocess.call([python, "-I", "-m", "triple", *sys.argv[1:]])
    print("[triple] Triple is not installed in any of these Pythons:", file=sys.stderr)
    for python in tried:
        print(f"  {python}", file=sys.stderr)
    print('[triple] Make .venv in the project folder (Setup-Venv.cmd, or pip install -e ".[mcp,voice,windows]"),'
          " or set TRIPLE_PYTHON to a python that has Triple.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
