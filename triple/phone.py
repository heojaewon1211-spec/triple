"""A message on the user's phone when a scheduled task ends: off until they set it up, through their own
Telegram bot (`triple phone`). The bot's key stays on this PC (%APPDATA%\\triple\\phone.json) and is never
shown to Claude; only a short result is sent, only to the chat that was set up."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from .config import default_config_path
from .memory import looks_secret

_TOKEN = re.compile(r"^\d{5,}:[\w-]{30,}$")


def phone_path() -> Path:
    return default_config_path().with_name("phone.json")


def _call(token: str, method: str, **params) -> dict:
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", json.dumps(params).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - a fixed https address
            return json.loads(r.read())
    except Exception as exc:  # noqa: BLE001 - the address holds the key: never let it into a message
        raise RuntimeError(f"Telegram did not answer ({type(exc).__name__})") from None


def _saved(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or phone_path()).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("token") and data.get("chat") else {}
    except (OSError, ValueError):
        return {}


def is_on() -> bool:
    return bool(_saved())


def set_up(token: str, call=_call) -> str:
    """Pair with the chat that wrote to the bot last."""
    token = token.strip()
    if not _TOKEN.match(token):
        raise ValueError("봇 키 모양이 아니에요 (예: 123456789:AA...)")
    chats = [u["message"]["chat"] for u in call(token, "getUpdates").get("result", [])
             if u.get("message", {}).get("chat", {}).get("type") == "private"]
    if not chats:
        raise ValueError("휴대폰 텔레그램에서 그 봇에게 아무 말이나 먼저 보내고 다시 해 주세요")
    chat = chats[-1]
    path = phone_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"token": token, "chat": chat["id"]}, f)
    call(token, "sendMessage", chat_id=chat["id"], text="Triple과 연결됐어요.")
    return str(chat.get("first_name") or chat["id"])


def turn_off() -> None:
    phone_path().unlink(missing_ok=True)


def send(text: str, call=_call) -> bool:
    data = _saved()
    if not data or not text.strip():
        return False
    if looks_secret(text):
        text = "작업이 끝났어요. (내용에 비밀번호나 번호 같은 것이 있어 PC에서 확인해 주세요)"
    try:
        call(data["token"], "sendMessage", chat_id=data["chat"], text=text[:500])
        return True
    except RuntimeError as exc:
        print(f"[triple] phone: {exc}", file=sys.stderr)
        return False
