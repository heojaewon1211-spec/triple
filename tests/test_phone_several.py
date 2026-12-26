"""2.8.0: several steps on the phone without Claude, and phone tasks that are kept as learned ones."""
import pytest
from test_fast_paths import desk  # noqa: F401
from test_v270_faster import reflex  # noqa: F401
from test_v270_phonehands import T, phone  # noqa: F401

from triple.hands import steps_to_keep
from triple.learn import describe_steps, replay


@pytest.mark.parametrize("said, steps", [
    ("폰에서 유튜브 열고 고양이 검색해줘", [{"open": "YouTube"}, {"search": "고양이"}]), ("폰에서 유튜브에서 아이유 노래 검색해줘", [{"open": "YouTube"}, {"search": "아이유 노래"}]),
    ("폰에서 메모 열고 새 메모 누르고 저장 눌러줘", [{"open": "메모"}, {"press": "새 메모"}, {"press": "저장"}]), ("폰에서 저장 눌러줘", [{"press": "저장"}]),
    ("폰에서 유튜브 열어줘", [{"open": "YouTube"}]), ("폰에서 토스 열고 송금 눌러줘", None), ("폰에서 유튜브 열고 제일 재밌는 거 틀어줘", None), ("폰에서 고양이 검색해줘", None),
    ("폰에서 유튜브 열고 그거 검색해줘", None), ("폰에서 카톡 열고 엄마한테 늦는다고 보내줘", None), ("폰에서 유튜브 열고 비밀번호 hunter2 검색해줘", None), ("폰에서 유튜브에서 고양이 검색하고 첫 번째 거 틀어줘", None)])
def test_what_is_certain(reflex, said, steps):  # noqa: F811
    got = reflex.there.several(said)
    assert (got and [s for _, s in got]) == steps


def test_the_search_of_any_app(reflex, phone):  # noqa: F811
    app = "com.google.android.youtube"
    phone.screens[app] = [T("홈"), T("검색")]
    phone.goes["검색"] = lambda p: p.screens.update({app: [T("YouTube 검색", "Edit", focus=True)]})
    assert reflex("폰에서 유튜브 열고 고양이 검색해줘") == "폰에서 YouTube 열기 → 폰에서 “고양이” 검색"
    assert phone.did[:3] == [("open", {"app": app}), ("press", "검색"), ("type", "YouTube 검색", "고양이", False)] and phone.did[3:] == [("type", "YouTube 검색", "", True)]


def test_no_search_there_is_claudes(reflex, phone):  # noqa: F811
    phone.screens["com.memo"] = [T("새 메모")]
    left = reflex("폰에서 메모 열고 우유 검색해줘")
    assert "Triple already did: 폰에서 메모 열기" in left and "No search field" in left and phone.did == [("open", {"app": "com.memo"})]


CALL = [("mcp__triple__phone_do", {"steps": [{"open": "메모"}, {"press": "새 메모"}, {"type": "우유", "into": "내용"}]}, True, "1. opened 메모\n2. pressed 새 메모\n3. wrote into 내용\nOn the phone: com.memo")]


def test_a_phone_task_is_kept_and_done_again(phone):  # noqa: F811
    steps = steps_to_keep("폰 메모에 우유 적어줘", CALL)
    assert [s["given"]["steps"] for s in steps] == [[{"open": "메모"}], [{"press": "새 메모"}], [{"type": "우유", "into": "내용"}]] and "on the phone: open '메모'" in describe_steps(steps)
    phone.screens["com.memo"] = [T("새 메모")]
    phone.goes["새 메모"] = lambda p: p.screens.update({"com.memo": [T("내용", "Edit")]})
    phone.direct._there = phone.hands
    assert "done: 3/3" in replay(steps, phone.direct) and phone.did[-1] == ("type", "내용", "우유", False)


def test_learned_on_the_phone_with_other_words(reflex, phone, monkeypatch):  # noqa: F811
    from triple.hands import same_with_other_words

    steps = lambda word: [{"action": "tool", "tool": "phone_do", "given": {"steps": [s]}} for s in ({"open": "메모"}, {"type": word, "into": "내용"})]  # noqa: E731
    said, kept, blanks = same_with_other_words([{"said": "폰 메모에 우유 적어줘", "steps": steps("우유")}], "폰 메모에 계란 적어줘", steps("계란"))
    assert kept[1]["given"]["steps"] == [{"type": "{쓸 말}", "into": "내용"}] and blanks == {"쓸 말": "우유"}
    monkeypatch.setattr(reflex, "_all_skills", lambda: [{"name": said, "said": said, "steps": kept, "blanks": blanks}])
    ran = []
    monkeypatch.setattr(reflex.direct, "run_skill", lambda *a: ran.append(a) or "done: 2/2 steps", raising=False)
    assert reflex("폰 메모에 두부 적어줘") and ran == [(said, 1, {"쓸 말": "두부"})]


@pytest.mark.parametrize("steps, said", [
    ([{"open": "메모"}, {"tap": [3, 4]}], "1. opened 메모\n2. OK"), ([{"press": 12}], "1. pressed x"), ([{"press": "보내기"}], "1. pressed 보내기"), ([{"press": "삭제"}], "1. pressed 삭제"),
    ([{"type": "안녕", "into": "메시지", "enter": True}], "1. wrote into 메시지 and pressed Enter"), ([{"open": "메모"}, {"press": "새 메모"}], "1. opened 메모\n2. No '새 메모' on the phone's screen")])
def test_what_would_not_be_the_same_again_is_not_kept(steps, said):
    assert steps_to_keep("폰에서 해줘", [("mcp__triple__phone_do", {"steps": steps}, True, said)]) == []
