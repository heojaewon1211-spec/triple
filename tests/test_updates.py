"""0.2.0: Triple says when a newer release is out (at most one check a day, never in the way)."""
import json

from triple.config import Config
from triple.updates import RELEASES, newer, update_notice


def reply(tag):
    return lambda url: json.dumps({"tag_name": tag, "html_url": f"{RELEASES}/tag/{tag}"})


def test_versions_compare_by_number():
    assert newer("v0.10.0", "0.9.3") and newer("0.2.1", "0.2.0") and newer("v1.0.0", "0.2.0")
    assert not newer("v0.2.0", "0.2.0") and not newer("0.1.9", "0.2.0") and not newer("nonsense", "0.2.0")


def test_a_newer_release_is_announced(tmp_path):
    msg = update_notice(Config(), current="0.2.0", fetch=reply("v0.3.0"), state=tmp_path / "u.json", now=1000)
    assert msg and "0.3.0" in msg and "releases" in msg


def test_the_same_version_says_nothing(tmp_path):
    assert update_notice(Config(), current="0.2.0", fetch=reply("v0.2.0"), state=tmp_path / "u.json", now=1) is None


def test_one_check_a_day(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps({"tag_name": "v0.3.0", "html_url": "x"})

    state = tmp_path / "u.json"
    first = update_notice(Config(), current="0.2.0", fetch=fetch, state=state, now=1000)
    again = update_notice(Config(), current="0.2.0", fetch=fetch, state=state, now=1000 + 3600)
    assert len(calls) == 1 and first == again  # the remembered answer, no second request
    update_notice(Config(), current="0.2.0", fetch=fetch, state=state, now=1000 + 90000)
    assert len(calls) == 2


def test_offline_or_broken_replies_are_silent(tmp_path):
    def offline(url):
        raise OSError("no network")

    assert update_notice(Config(), current="0.2.0", fetch=offline, state=tmp_path / "a.json", now=1) is None
    assert update_notice(Config(), current="0.2.0", fetch=lambda u: "<html>", state=tmp_path / "b.json", now=1) is None


def test_it_can_be_turned_off(tmp_path):
    def never(url):
        raise AssertionError("no request when check_updates is off")

    assert update_notice(Config(check_updates=False), current="0.2.0", fetch=never, state=tmp_path / "u.json") is None
