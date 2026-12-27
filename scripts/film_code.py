"""The bakery's little order program with two mistakes in it, and an editor set up for the film."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ORDER = '''"""동네 빵집 주문 계산"""

PRICE = {"식빵": 4500, "케이크": 32000, "쿠키": 2500}


def total(order):
    """주문한 빵값을 모두 더한다"""
    won = 0
    for name, count in order.items():
        won += PRICE[name]
    return won


def delivery(won):
    """3만 원부터 배달비가 없다"""
    if won > 30000:
        return 0
    return 3000
'''
TEST = '''from order import delivery, total


def test_식빵_하나():
    assert total({"식빵": 1}) == 4500


def test_케이크_두_개():
    assert total({"케이크": 2}) == 64000


def test_작은_주문은_배달비가_있다():
    assert delivery(12000) == 3000


def test_3만원이면_배달비가_없다():
    assert delivery(30000) == 0
'''


def setup(where: Path) -> None:
    where.mkdir(parents=True, exist_ok=True)
    for name, text in (("order.py", ORDER), ("test_order.py", TEST), ("pytest.ini", "[pytest]\naddopts = -q --tb=no -rf --color=yes -p no:cacheprovider\n"), (".gitignore", "__pycache__/\n")):
        (where / name).write_text(text, encoding="utf-8", newline="\n")
    there = where.parent / "saved.git"

    def git(*args) -> None:
        subprocess.run(["git", *args], cwd=where, check=True, capture_output=True)

    subprocess.run(["git", "init", "--bare", "-q", str(there)], check=True)
    git("init", "-q", "-b", "main")
    git("config", "user.name", "bakery"), git("config", "user.email", "bakery@example.com"), git("config", "core.autocrlf", "false")
    git("add", "."), git("commit", "-q", "-m", "주문 계산")
    git("remote", "add", "origin", str(there)), git("push", "-q", "-u", "origin", "main")
    user = Path(os.environ["APPDATA"]) / "Code" / "User"
    user.mkdir(parents=True, exist_ok=True)
    (user / "settings.json").write_text(json.dumps({
        "security.workspace.trust.enabled": False, "workbench.startupEditor": "none", "telemetry.telemetryLevel": "off", "update.mode": "none", "chat.disableAIFeatures": True,
        "workbench.secondarySideBar.defaultVisibility": "hidden", "extensions.ignoreRecommendations": True, "editor.minimap.enabled": False, "breadcrumbs.enabled": False, "editor.stickyScroll.enabled": False,
        "editor.fontSize": 21, "editor.lineHeight": 1.5, "editor.fontFamily": "Consolas, 'Malgun Gothic', monospace", "editor.scrollBeyondLastLine": False, "terminal.integrated.fontSize": 18,
        "terminal.integrated.fontFamily": "Consolas, 'Malgun Gothic', monospace", "git.openRepositoryInParentFolders": "never", "git.confirmSync": False, "git.autofetch": False, "window.commandCenter": False,
        "files.exclude": {"**/__pycache__": True, "**/.git": True, ".gitignore": True, "pytest.ini": True}, "files.eol": "\n", "outline.showFiles": False,
        "terminal.integrated.profiles.windows": {"빵집": {"path": "pwsh.exe", "args": ["-NoLogo", "-NoProfile", "-NoExit", "-Command", "function prompt { '빵집 주문> ' }; Set-PSReadLineOption -PredictionSource None"]}},
        "terminal.integrated.defaultProfile.windows": "빵집"}, ensure_ascii=False), encoding="utf-8")
