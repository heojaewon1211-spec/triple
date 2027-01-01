"""The user's Android phone: found in the home network, connected once with the code on its screen (android/), then used
over TLS. The key of the phone is remembered at the first time; another one is refused."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import ssl
import threading
import time
from pathlib import Path

from .filelock import locked, read_json, write_json

PORT, ASK_PORT = 47654, 47653
ROUNDS = 200_000
LONGEST = 64 * 1024 * 1024


class PhoneError(RuntimeError):
    """What went wrong, for the user (Korean)."""


def _key(code: str, certificate: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), hashlib.sha256(certificate).digest(), ROUNDS)


def _proof(key: bytes, who: str, nonce: str) -> str:
    return hmac.new(key, f"{who}|{nonce}".encode(), "sha256").hexdigest()


def clean_code(code: str) -> str:
    code = "".join(c for c in str(code).upper() if c.isalnum())
    if len(code) != 8 or not code.isascii():
        raise PhoneError("코드는 여덟 글자예요. 폰 화면에 있는 그대로 적어 주세요.")
    return code


IDLE = 60  # seconds: a connection that was not used for longer is made anew (the phone ends it after 180)


class _Wire:
    """One TLS connection: a JSON object a line, each way."""

    def __init__(self, address: str, seconds: float = 5.0) -> None:
        host, _, port = address.partition(":")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE  # its own key: the caller compares it with the known one
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        raw = socket.create_connection((host, int(port or PORT)), seconds)
        try:
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = tls.wrap_socket(raw)
        except BaseException:
            raw.close()
            raise
        self.certificate = self.sock.getpeercert(binary_form=True) or b""
        self._in = self.sock.makefile("rb")

    def say(self, what: dict) -> None:
        self.sock.sendall(json.dumps(what, ensure_ascii=False).encode() + b"\n")

    def hear(self, seconds: float) -> dict:
        self.sock.settimeout(seconds)
        line = self._in.readline(LONGEST)
        if not line.endswith(b"\n"):
            raise ConnectionError("the phone ended the connection")
        got = json.loads(line)
        if not isinstance(got, dict):
            raise ConnectionError("not Triple")
        return got

    def close(self) -> None:
        for c in (self._in, self.sock):
            try:
                c.close()
            except OSError:
                pass


def _broadcasts() -> list[str]:
    out = ["255.255.255.255"]
    try:
        for *_, (ip, *_rest) in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if not ip.startswith("127."):
                out.append(ip.rsplit(".", 1)[0] + ".255")  # with several networks the first goes to one of them only
    except OSError:
        pass
    return list(dict.fromkeys(out))


def find(seconds: float = 1.5, to: list[str] | None = None, port: int = ASK_PORT) -> list[dict]:
    """The phones with Triple on in this network: [{phone, name, address}]. The name comes only while its code is shown."""
    found: dict[str, dict] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        end, again = time.monotonic() + seconds, 0.0
        while (now := time.monotonic()) < end:
            if now >= again:
                again = now + 0.5
                for where in to or _broadcasts():
                    try:
                        s.sendto(b"TRIPLE? 1", (where, port))
                    except OSError:
                        pass
            s.settimeout(max(0.01, min(again, end) - now))
            try:
                data, (ip, _) = s.recvfrom(2048)
                got = json.loads(data)
                if got.get("triple") == 1 and got.get("phone"):
                    found[str(got["phone"])] = {"phone": str(got["phone"]), "name": str(got.get("name") or "")[:60],
                                                "address": f"{ip}:{int(got.get('port') or PORT)}"}
            except (OSError, ValueError, AttributeError):
                continue
    return list(found.values())


class Phones:
    """The phones this PC is connected with, in the user's own folder."""

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            from .config import default_config_path

            path = default_config_path().with_name("android.json")
        self.path = path

    def all(self) -> list[dict]:
        rows = read_json(self.path, [])
        return [r for r in rows if isinstance(r, dict) and r.get("token")] if isinstance(rows, list) else []

    def _keep(self, change) -> None:
        with locked(self.path):
            write_json(self.path, change(self.all()))
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def forget(self, phone: str) -> None:
        self._keep(lambda rows: [r for r in rows if r["phone"] != phone])

    def moved(self, phone: str, address: str) -> None:
        self._keep(lambda rows: [{**r, "address": address} if r["phone"] == phone else r for r in rows])

    def heard(self, phone: str, number: int | None = None) -> int:
        """The last thing asked on that phone that was taken; with `number` it is that one from now on."""
        if number is not None:
            self._keep(lambda rows: [{**r, "heard": number} if r["phone"] == phone else r for r in rows])
            return number
        return next((int(r.get("heard") or 0) for r in self.all() if r["phone"] == phone), 0)

    def pair(self, code: str, address: str = "") -> dict:
        """Connect the phone that shows `code`. Without an address the one that is just showing a code is taken."""
        code = clean_code(code)
        if not address.strip():
            showing = [p for p in find(2.0) if p["name"]]
            if not showing:
                raise PhoneError("폰을 찾지 못했어요. 폰과 PC가 같은 와이파이인지 보고, 폰 화면에 있는 주소도 적어 주세요.")
            if len(showing) > 1:
                raise PhoneError("코드를 보여주는 폰이 여럿이에요. 폰 화면에 있는 주소도 적어 주세요.")
            address = showing[0]["address"]
        try:
            wire = _Wire(address.strip())
        except (OSError, ValueError) as exc:
            raise PhoneError("폰에 닿지 않아요. 같은 와이파이인지, 폰에서 Triple이 켜져 있는지 봐 주세요.") from exc
        try:
            key, nonce = _key(code, wire.certificate), secrets.token_hex(16)
            wire.say({"do": "pair", "name": socket.gethostname()[:40], "nonce": nonce, "proof": _proof(key, "pc", nonce)})
            got = wire.hear(15)
        except (OSError, ValueError) as exc:
            raise PhoneError("폰과 이어지다가 끊겼어요. 다시 해 주세요.") from exc
        finally:
            wire.close()
        if not got.get("ok"):
            raise PhoneError("코드 시간이 지났어요. 폰에서 새 코드를 받아 주세요." if got.get("error") == "no code" else "코드가 달라요. 폰 화면을 보고 다시 적어 주세요.")
        if not hmac.compare_digest(str(got.get("proof")), _proof(key, "phone", nonce)):
            raise PhoneError("이 폰을 믿을 수 없어서 연결하지 않았어요.")  # it does not know the code itself
        row = {"phone": str(got["phone"]), "name": str(got.get("name") or "휴대폰")[:60], "version": str(got.get("version") or "")[:20], "address": address.strip(), "token": str(got["token"]),
               "key": hashlib.sha256(wire.certificate).hexdigest()}
        before = next((r for r in self.all() if r["phone"] == row["phone"]), None)
        self._keep(lambda rows: [*(r for r in rows if r["phone"] != row["phone"]), row])
        if before is not None and before.get("key") == row["key"]:  # connected again: else this PC would stand there twice
            try:
                Phone({**before, "address": row["address"]}, finder=list).ask("forget me", 5)
            except PhoneError:  # it had forgotten that one already
                pass
        return row


class Phone:
    """A connected phone. The connection is made when it is needed and again when it broke."""

    def __init__(self, row: dict, phones: Phones | None = None, finder=find) -> None:
        self.row, self._phones, self._find = dict(row), phones, finder
        self._wire: _Wire | None = None
        self._lock = threading.Lock()
        self._n, self._hung_up, self._used = 0, False, 0.0
        self.about: dict = {}

    def _connect(self, address: str) -> None:
        wire = _Wire(address, 3.0)
        try:
            if not hmac.compare_digest(hashlib.sha256(wire.certificate).hexdigest(), self.row["key"]):
                raise PhoneError("다른 기기가 폰의 주소를 쓰고 있어요. 연결하지 않았어요.")  # before the token is said
            wire.say({"do": "hello", "token": self.row["token"]})
            got = wire.hear(10)
            if not got.get("ok"):
                raise PhoneError("폰에서 이 PC의 연결을 끊었어요. 설정에서 다시 연결해 주세요.")
        except BaseException:
            wire.close()
            raise
        self._wire, self.about = wire, got

    def _open(self) -> None:
        wrong = None
        try:
            return self._connect(self.row["address"])
        except (OSError, ValueError):
            pass
        except PhoneError as exc:  # the router gave its address to another device, perhaps
            wrong = exc
        for p in self._find():  # it has another address now
            if p["phone"] == self.row["phone"] and p["address"] != self.row["address"]:
                try:
                    self._connect(p["address"])
                except (OSError, ValueError):
                    break
                self.row["address"] = p["address"]
                if self._phones is not None:
                    self._phones.moved(self.row["phone"], p["address"])
                return None
        raise wrong or PhoneError("폰에 닿지 않아요. 폰이 켜져 있고 같은 와이파이인지, 폰에서 Triple이 켜져 있는지 봐 주세요.")

    def ask(self, do: str, seconds: float = 15.0, **given) -> dict:
        """The phone's answer; PhoneError when there is none or it could not. Never sent twice: whether it was done is not known then."""
        with self._lock:
            if time.monotonic() - self._used > IDLE:  # the phone may have changed its network since: a dead line would only say so much later
                self._drop()
            if self._wire is None:
                self._open()
            if self._hung_up:  # while it was still connecting
                self._drop()
                raise PhoneError("not asked any more")
            self._n += 1
            asked = {"id": self._n, "do": do, **given}
            try:
                self._wire.say(asked)
                got = self._wire.hear(seconds)
                if got.get("id") != self._n:
                    raise ConnectionError("out of step")
                self._used = time.monotonic()
            except (OSError, ValueError) as exc:
                self._drop()
                raise PhoneError("폰과의 연결이 끊겼어요. 방금 한 것이 됐는지 폰 화면을 봐야 해요.") from exc
        if not got.get("ok"):
            exc = PhoneError(str(got.get("error") or "폰이 하지 못했어요."))
            exc.stopped = got.get("stopped") is True  # the user pressed 멈춤 there
            raise exc
        return got

    def _drop(self) -> None:
        wire, self._wire = self._wire, None
        if wire is not None:
            wire.close()

    def hang_up(self) -> None:
        """Ends the connection under a question that is still waiting for its answer (which then fails)."""
        self._hung_up, wire = True, self._wire
        if wire is not None:
            try:
                wire.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self) -> None:
        with self._lock:
            self._drop()


def ask_both(overlay, work: Phone | None, aside: Phone, task: str, card: str, title: str, body: str, seconds: float, proceed: bool = False,
             after: float = 0.0) -> str:
    """The question on the PC and on the phone at once (there `after` so many seconds without an answer here): the first answer counts, and
    takes the other card away. A phone that is locked shows it as a notification first.
    "yes", "no", "late" (nobody answered) or "stop" (on the phone). `work`: a link that is free, to take the phone's card away with."""
    there, over, here = {"answer": ""}, threading.Event(), threading.Event()

    def ask() -> None:
        try:
            if after and here.wait(after):
                return
            up = int(seconds - after)
            got = aside.ask("confirm", up + 10, task=task, title=title, body=body, yes="하기" if work is None else "누르기", up=up, **({"hold": True} if work is None else {}))
            there["answer"] = str(got.get("answer") or "")
        except PhoneError:  # locked, an older app or gone: the PC's card is there
            pass
        finally:
            over.set()
        if there["answer"] in ("yes", "no", "stop"):
            overlay.answer_card(there["answer"] == "yes")

    threading.Thread(target=ask, name="triple-phone-card", daemon=True).start()
    if getattr(overlay, "interactive", True):
        ok = overlay.confirm(card, seconds, proceed)
        late = bool(getattr(overlay, "unanswered", False))
        here.set()
        if after:
            over.wait(0.05)  # it did not get to the phone at all
    else:  # no card on this PC: the phone is asked alone
        over.wait(seconds + 10)
        ok, late = there["answer"] == "yes", there["answer"] not in ("yes", "no", "stop")
    if not over.is_set():  # answered here: the phone's card goes
        free = work or Phone(aside.row, aside._phones)
        end = time.monotonic() + 3
        while not over.is_set() and time.monotonic() < end:  # said again: the card may only just be coming up there
            try:
                free.ask("answered", 5)
            except PhoneError:
                break
            over.wait(0.15)
        if work is None:
            free.close()
    aside.hang_up()  # and one that has not come up by now never does
    if over.is_set():
        aside.close()
    if there["answer"] in ("stop", "no"):
        return there["answer"]
    return "yes" if ok else "late" if late and there["answer"] != "yes" else "no"
