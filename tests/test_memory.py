"""0.3.0: Triple remembers on this PC what the user tells it to (preferences, usual apps and sites) and the
tasks it did, so later requests can be short. Secrets are refused."""
import pytest

from triple.memory import Memory


@pytest.fixture
def mem(tmp_path):
    return Memory(tmp_path / "memory.json")


def test_facts_are_kept_found_and_forgotten(mem, tmp_path):
    a = mem.remember("메일은 지메일을 쓴다")
    b = mem.remember("보고서는 문서 폴더의 '주간보고' 파일")
    assert [f["text"] for f in mem.facts()] == ["메일은 지메일을 쓴다", "보고서는 문서 폴더의 '주간보고' 파일"]
    assert [f["id"] for f in mem.facts("보고서")] == [b]
    assert mem.forget(a) and not mem.forget(999)
    again = Memory(tmp_path / "memory.json")  # another process, later
    assert [f["id"] for f in again.facts()] == [b]


def test_the_same_fact_twice_is_kept_once(mem):
    assert mem.remember("다크 모드를 좋아함") == mem.remember("  다크 모드를 좋아함 ")
    assert len(mem.facts()) == 1


@pytest.mark.parametrize("secret", ["비밀번호는 hunter2", "password: abc123", "카드 4111 1111 1111 1111",
                                    "주민번호 900101-1234567", "my pw is qwerty",
                                    "내 핀은 1234", "계좌 110-123-456789", "여권번호 M12345678", "비번 abcd",
                                    "api key sk-ant-abcdefghijklmnopqrstuvwxyz", "카드번호는4111111111111111이야",
                                    "인증번호 482913", "비밀번호: 사과나무"])
def test_secrets_are_refused(mem, secret):
    with pytest.raises(ValueError):
        mem.remember(secret)
    assert mem.facts() == []


def test_tasks_are_recorded_and_only_the_last_ones_kept(mem):
    for i in range(250):
        mem.note_task(f"작업 {i}", "done")
    tasks = mem.tasks()
    assert len(tasks) == 200 and tasks[-1]["request"] == "작업 249"
    assert [t["request"] for t in mem.tasks("작업 24", limit=3)] == ["작업 247", "작업 248", "작업 249"]


def test_the_summary_for_claude(mem):
    assert mem.summary() == ""
    mem.remember("메일은 지메일")
    mem.note_task("메모장에 장보기 목록", "썼음")
    text = mem.summary()
    assert "메일은 지메일" in text and "메모장에 장보기 목록" in text


def test_a_broken_file_does_not_stop_triple(tmp_path):
    p = tmp_path / "memory.json"
    p.write_text("{not json", encoding="utf-8")
    m = Memory(p)
    assert m.facts() == []
    m.remember("새로 시작")
    assert [f["text"] for f in Memory(p).facts()] == ["새로 시작"]


@pytest.mark.parametrize("fact", ["비밀번호 칸은 항상 가려줘", "비밀번호 저장하지 마", "암호 화폐 시세는 업비트에서 봐",
                                  "PIN tumbler 키보드 좋아함", "전화번호 010-1234-5678", "캠핑은 2026-12-25 10:00",
                                  "쇼핑은 1234마트에서", "비밀번호 관리는 Bitwarden"])
def test_talking_about_secrets_is_not_a_secret(mem, fact):
    assert mem.remember(fact)


def test_a_secret_in_a_result_is_not_kept(mem):
    mem.note_task("로그인 정보 찾기", "비밀번호는 hunter2 였어요")
    assert mem.tasks()[-1]["result"] == ""
