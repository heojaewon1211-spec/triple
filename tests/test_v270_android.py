"""2.7, part 2: this PC and a phone, against a pretend phone that talks as android/…/Link.java does."""
import datetime
import json
import socket
import ssl
import threading

import pytest

pytest.importorskip("cryptography")
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from triple import android as P
from triple.android import Phone, PhoneError, Phones, _key, _proof


class Pretend:
    """The phone."""

    def __init__(self, folder, code="ABCD2345", knows_code=True):
        self.code, self.tokens, self.said, self.knows_code, self.breaks = code, set(), [], knows_code, False
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "phone")])
        day = datetime.datetime(2020, 1, 1)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
                .not_valid_before(day).not_valid_after(day.replace(year=2060)).sign(key, hashes.SHA256()))
        self.der = cert.public_bytes(serialization.Encoding.DER)
        pem = folder / f"{id(self)}.pem"
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                        + cert.public_bytes(serialization.Encoding.PEM))
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(pem)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{self.server.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                raw, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(raw,), daemon=True).start()

    def _talk(self, raw):
        try:
            with self.tls.wrap_socket(raw, server_side=True) as s, s.makefile("rb") as lines:
                def say(**what):
                    s.sendall(json.dumps(what).encode() + b"\n")

                first = json.loads(lines.readline())
                self.said.append(first)
                if first["do"] == "pair":
                    if self.code is None:
                        return say(ok=False, error="no code")
                    key = _key(self.code, self.der)
                    if self.knows_code and first["proof"] != _proof(key, "pc", first["nonce"]):
                        return say(ok=False, error="wrong code")
                    self.code = None
                    token = "tuvw"[len(self.tokens)] * 64
                    self.tokens.add(token)
                    say(ok=True, phone="p1", name="Pixel", token=token, proof=_proof(key, "phone", first["nonce"]) if self.knows_code else "0" * 64)
                elif first.get("token") not in self.tokens:
                    return say(ok=False, error="not connected")
                else:
                    say(ok=True, phone="p1", name="Pixel")
                for line in lines:
                    ask = json.loads(line)
                    self.said.append(ask)
                    if self.breaks:
                        self.breaks = False
                        return
                    if ask["do"] == "forget me":
                        self.tokens.discard(first["token"])
                    say(ok=ask["do"] in ("ping", "forget me"), id=ask["id"], error="unknown")
        except (OSError, ValueError):
            pass

    def close(self):
        self.server.close()


@pytest.fixture
def phone(tmp_path):
    p = Pretend(tmp_path)
    yield p
    p.close()


@pytest.fixture
def phones(tmp_path):
    return Phones(tmp_path / "phones.json")


def test_both_sides_reckon_alike():  # the same numbers stand in android/…/SecretTest.java
    key = _key("ABCD2345", b"certificate")
    assert key.hex() == "1df0e4abdd838a9e29a625bc82127a4724616674e94f0ebdc337a84a468537dd"
    assert _proof(key, "pc", "nonce") == "1d065a01498fcd354fc22b218340fcd7dc649abf09b6c29c9f9d2d18e9e68974"


def test_connected_with_the_code_and_asked(phone, phones):
    row = phones.pair("abcd 2345", phone.address)
    assert phones.all() == [row] and row["name"] == "Pixel"
    assert "ABCD2345" not in json.dumps(phone.said)  # the code itself is never sent
    link = Phone(row, phones)
    assert link.ask("ping")["ok"] and link.ask("ping")["ok"]
    assert [s["do"] for s in phone.said] == ["pair", "hello", "ping", "ping"]
    with pytest.raises(PhoneError, match="unknown"):
        link.ask("dance")
    link.close()


@pytest.mark.parametrize("code, there, said", [("ABCD2346", True, "코드가 달라요"), ("ABC", True, "여덟 글자"), ("ABCD2345", False, "닿지 않아요")])
def test_not_connected(phone, phones, code, there, said):
    if not there:
        phone.close()
    with pytest.raises(PhoneError, match=said):
        phones.pair(code, phone.address if there else "127.0.0.1:9")
    assert phones.all() == []


def test_a_code_that_is_over(phone, phones):
    phone.code = None
    with pytest.raises(PhoneError, match="시간이 지났어요"):
        phones.pair("ABCD2345", phone.address)


def test_one_that_does_not_know_the_code_is_not_trusted(tmp_path, phones):
    p = Pretend(tmp_path, knows_code=False)
    with pytest.raises(PhoneError, match="믿을 수 없어서"):
        phones.pair("ABCD2345", p.address)
    assert phones.all() == []
    p.close()


def test_another_device_at_its_address_never_hears_the_token(tmp_path, phone, phones):
    row = phones.pair("ABCD2345", phone.address)
    other = Pretend(tmp_path)
    with pytest.raises(PhoneError, match="다른 기기"):
        Phone({**row, "address": other.address}, phones, finder=list).ask("ping")
    assert other.said == []
    # and its own new address is found again
    link = Phone({**row, "address": other.address}, phones, finder=lambda: [{"phone": "p1", "name": "", "address": phone.address}])
    assert link.ask("ping")["ok"] and phones.all()[0]["address"] == phone.address
    link.close()
    other.close()


def test_what_broke_off_is_not_sent_twice(phone, phones):
    link = Phone(phones.pair("ABCD2345", phone.address), phones, finder=list)
    link.ask("ping")
    phone.breaks = True
    with pytest.raises(PhoneError, match="끊겼어요"):
        link.ask("press")
    assert [s["do"] for s in phone.said].count("press") == 1
    assert link.ask("ping")["ok"]  # the next one connects again
    link.close()


def test_the_phone_ended_it(phone, phones):
    row = phones.pair("ABCD2345", phone.address)
    phone.tokens.clear()
    with pytest.raises(PhoneError, match="연결을 끊었어요"):
        Phone(row, phones, finder=list).ask("ping")


def test_found_in_the_network(monkeypatch, phone, phones):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))

        def answer():
            _, where = s.recvfrom(64)
            s.sendto(b"junk", where)
            s.sendto(json.dumps({"triple": 1, "phone": "p1", "name": "Pixel", "port": int(phone.address.split(":")[1])}).encode(), where)
        threading.Thread(target=answer, daemon=True).start()
        found = P.find(0.4, ["127.0.0.1"], s.getsockname()[1])
    assert found == [{"phone": "p1", "name": "Pixel", "address": phone.address}]
    monkeypatch.setattr(P, "find", lambda seconds: found)
    assert phones.pair("ABCD2345")["phone"] == "p1"
    monkeypatch.setattr(P, "find", lambda seconds: [{**found[0], "name": ""}])
    with pytest.raises(PhoneError, match="찾지 못했어요"):
        phones.pair("ABCD2345")


def test_the_settings_page_connects_tries_and_forgets(phone, phones, monkeypatch):
    from triple.app import App

    monkeypatch.setattr(P, "Phones", lambda: phones)
    monkeypatch.setattr(P, "find", lambda *a: [])
    a = App.__new__(App)
    a._lock, a._running, a._session, a._session_of, a._spare, a._closed, a._line = threading.RLock(), None, None, None, None, True, None
    with pytest.raises(ValueError, match="코드가 달라요"):
        a.pair_phone("ABCD2346", phone.address)
    from types import SimpleNamespace as NS

    closed = []
    a._spare = NS(close=lambda: closed.append(1))  # started before the phone was known: it has no tools for it
    assert a.pair_phone("ABCD2345", phone.address) == [{"phone": "p1", "name": "Pixel"}]  # the page never sees the token
    assert closed == [1] and a._spare is None
    assert a.try_phone("p1") == "폰과 잘 이어져요."
    assert a.forget_phone("p1") == [] and not phone.tokens


def test_connected_again_it_stands_there_once(phone, phones):
    phones.pair("ABCD2345", phone.address)
    phone.code = "ABCD2345"
    row = phones.pair("ABCD2345", phone.address)
    assert phone.tokens == {"u" * 64} == {row["token"]} and len(phones.all()) == 1
    Phone(row, phones).ask("ping")


def test_a_line_that_rested_long_is_made_anew(phone, phones, monkeypatch):
    link = Phone(phones.pair("ABCD2345", phone.address), phones)
    link.ask("ping")
    link._wire.sock.shutdown(2)  # the phone was in another network meanwhile
    link._used -= 61
    link.ask("ping")
