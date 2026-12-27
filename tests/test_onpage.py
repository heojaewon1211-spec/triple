"""2.7.2: a sentence is fitted to the names that are in the window in front, on any page: what fits is done without Claude."""
import pytest
from test_fast_paths import desk  # noqa: F401

from triple.onpage import fit, may_fit
from triple.uia import Element


def page(*rows):
    """"이름" is a field, "[ ] 남" a box or a round button, "[x] 광고" one that is on, "<저장>" a button, "{직업}" a list, "=회원 정보" words."""
    out = []
    for i, r in enumerate(rows):
        kind, name, state = ("RadioButton" if r.startswith("( )") else "CheckBox", r[3:].strip(), "on" if r[1] == "x" else "off") if r[0] in "[(" else \
            ("Button", r[1:-1], "") if r[0] == "<" else ("ComboBox", r[1:-1], "") if r[0] == "{" else ("Text", r[1:], "") if r[0] == "=" else ("Edit", r, "")
        out.append(Element(name, kind, (0, 40 * i, 300, 40 * i + 30), state=state))
    return out


JOIN = page("=회원 정보", "이름 *", "생년월일", "휴대폰 번호 (필수)", "이메일 주소를 입력하세요", "=성별", "( ) 남", "( ) 여", "{직업}", "[ ] [필수] 이용약관에 동의합니다",
            "[ ] [선택] 광고 수신에 동의합니다", "<저장>", "<취소>")
SHOP = page("상품 검색", "<검색>", "{색상}", "수량", "<장바구니 담기>", "<바로 구매>")
MAIL = page("받는 사람", "참조", "제목", "편지 본문", "<보내기>", "<임시저장>")
EN = page("Full name", "Phone number", "Email", "( ) Male", "( ) Female", "{Country}", "[x] Subscribe to news", "<Save>")
TWO = page("보내는 분 이름", "받는 분 이름", "<저장>")


def said(steps):
    return steps and [(s[0], *(x.name if isinstance(x, Element) else x for x in s[1:])) for s in steps]


@pytest.mark.parametrize("where, text, steps", [
    (JOIN, "이름 김민수, 생년월일 2000-03-05, 전화번호 010-1234-5678, 남자, 직업은 회사원, 약관 동의로 채우고 저장해줘",
     [("fill", "이름 *", "김민수"), ("fill", "생년월일", "2000-03-05"), ("fill", "휴대폰 번호 (필수)", "010-1234-5678"), ("tick", "남", True), ("fill", "직업", "회사원"),
      ("tick", "[필수] 이용약관에 동의합니다", True), ("press", "저장")]),
    (JOIN, "여기 이름은 박서연, 이메일은 seo@a.kr로 적어줘", [("fill", "이름 *", "박서연"), ("fill", "이메일 주소를 입력하세요", "seo@a.kr")]),
    (JOIN, "이름은 박서연으로 적고 전화번호는 01012345678로 적고 여자 고르고 저장 눌러줘",
     [("fill", "이름 *", "박서연"), ("fill", "휴대폰 번호 (필수)", "01012345678"), ("tick", "여", True), ("press", "저장")]),
    (JOIN, "성별은 여자로 선택해줘", [("tick", "여", True)]),
    (JOIN, "이름: 김민수, 생일: 1999-01-02 입력해줘", [("fill", "이름 *", "김민수"), ("fill", "생년월일", "1999-01-02")]),
    (JOIN, "약관 동의 체크하고 광고 수신은 빼고 저장해줘", [("tick", "[필수] 이용약관에 동의합니다", True), ("rest", "광고 수신은 빼고 저장해줘")]),
    (JOIN, "광고 수신 동의 체크해줘", [("tick", "[선택] 광고 수신에 동의합니다", True)]),
    (JOIN, "이름 김민수, 직업 학생 채워줘. 저장은 하지 마", [("fill", "이름 *", "김민수"), ("fill", "직업", "학생")]),
    (JOIN, "이름 김민수 적고 다음 페이지로 넘어가서 카드 골라줘", [("fill", "이름 *", "김민수"), ("rest", "다음 페이지로 넘어가서 카드 골라줘")]),
    (SHOP, "여기서 무선 마우스를 검색해서 가장 싼 걸 검정색으로 장바구니에 담아줘",
     [("search", "상품 검색", "무선 마우스", "검색"), ("rest", "가장 싼 걸 검정색으로 장바구니에 담아줘")]),
    (SHOP, "이 사이트에서 '아이폰 17 케이스' 검색해줘", [("search", "상품 검색", "아이폰 17 케이스", "검색")]),
    (SHOP, "색상은 검정, 수량 3으로 골라줘", [("fill", "색상", "검정"), ("fill", "수량", "3")]),
    (SHOP, "색은 검정으로 고르고 장바구니 담기 눌러줘", [("fill", "색상", "검정"), ("press", "장바구니 담기")]),
    (MAIL, "받는 사람 kim@example.com, 제목 회의, 내용은 '내일 3시에, 회의실로 와주세요'로 써줘. 보내지는 마",
     [("fill", "받는 사람", "kim@example.com"), ("fill", "제목", "회의"), ("fill", "편지 본문", "내일 3시에, 회의실로 와주세요")]),
    (MAIL, "받는 사람 kim@example.com, 제목 회의, 내용은 '내일 3시에 회의실로 와주세요'로 편지를 써줘. 보내지는 마",
     [("fill", "받는 사람", "kim@example.com"), ("fill", "제목", "회의"), ("fill", "편지 본문", "내일 3시에 회의실로 와주세요")]),
    (MAIL, "kim@example.com한테 제목 회의, 내용 내일 봐요로 메일 보내줘", [("fill", "받는 사람", "kim@example.com"), ("fill", "제목", "회의"), ("fill", "편지 본문", "내일 봐요"), ("press", "보내기")]),
    (MAIL, "a@b.co에게 '내일 늦어요'라고 메일 써줘", [("fill", "받는 사람", "a@b.co"), ("fill", "편지 본문", "내일 늦어요")]),
    (MAIL, "받는 사람 엄마, 제목 회의로 메일 보내줘", [("fill", "받는 사람", "엄마"), ("fill", "제목", "회의"), ("rest", "보내줘")]),
    (MAIL, "a@b.co한테 '회의 3시, 회의실'이라고 메일 보내줘", [("fill", "받는 사람", "a@b.co"), ("fill", "편지 본문", "회의 3시, 회의실"), ("press", "보내기")]),
    (EN, "이름 Kim Minsu, 전화번호 010-1111-2222, 여자, 국가 Korea로 채워줘",
     [("fill", "Full name", "Kim Minsu"), ("fill", "Phone number", "010-1111-2222"), ("tick", "Female", True), ("fill", "Country", "Korea")]),
    (EN, "Email은 a@b.co로 적고 Save 눌러줘", [("fill", "Email", "a@b.co"), ("press", "Save")]),
    (TWO, "받는 분 이름은 김하나로 적어줘", [("fill", "받는 분 이름", "김하나")]),
    (page("주소"), "주소는 종로로 적어줘", [("fill", "주소", "종로")]),
    (page("도시"), "도시는 서울로 적어줘", [("fill", "도시", "서울")]),
])
def test_what_fits(where, text, steps):
    assert said(fit(text, where)) == steps
    assert steps is None or may_fit(text)


@pytest.mark.parametrize("where, text", [
    (JOIN, "이름 적어줘"), (JOIN, "내 이름 적어줘"), (JOIN, "이름은 아까 그거로 적어줘"), (JOIN, "생년월일은 오늘로 적어줘"), (JOIN, "별명은 토리로 적어줘"),
    (JOIN, "이름 김민수, 취미 낚시로 채워줘"), (JOIN, "이름은 고양이라고 적어줘"), (JOIN, "이름 김민수 적지 마"), (JOIN, "이름 김민수로 채우면 돼?"), (JOIN, "이름 김민수, 이름 김하나로 채워줘"),
    (JOIN, "동의 체크해줘"), (JOIN, "전부 체크해줘"), (JOIN, "시 한 편 써줘"), (JOIN, "재미있는 이름 써줘"), (TWO, "이름은 김하나로 적어줘"),
    (SHOP, "무선 마우스 검색해줘"), (SHOP, "여기서 그거 검색해줘"), (page("이름"), "여기서 커피 검색해줘"), (MAIL, "제목은 알아서 적어줘"), (MAIL, "내용은 김 과장님께 드릴 사과의 말을 써줘"),
    (JOIN, "이름 한글로 적어줘"), (JOIN, "이메일은 회사 메일로 적어줘"), (JOIN, "전화번호는 있는 걸로 적어줘"), (JOIN, "주소 서울, 이름 김민수로 적어줘"), (SHOP, "수량 두 개로 바꿔줘"),
    (page("메모"), "메모장에 우유 적어줘"), (JOIN, "직업은 회사원이고 이름은 김민수야"), (JOIN, "")])
def test_what_does_not_fit_is_claudes(where, text):
    assert fit(text, where) is None


def test_a_password_or_a_grey_field_is_never_filled():
    a, b = Element("비밀번호", "Edit", (0, 0, 9, 9), True), Element("이름", "Edit", (0, 0, 9, 9), enabled=False)
    assert fit("비밀번호는 abc로 적어줘", [a]) is None and fit("이름은 김하나로 적어줘", [b]) is None


# done, not only understood ----------------------------------------------------------------------------------
@pytest.fixture
def front(desk):  # noqa: F811
    def make(where, **cfg):
        from triple.reflex import Reflex

        t, uia, ex, ov = desk(*where, **cfg)
        return Reflex(t, (5, 5)), uia, ex, ov
    return make


def test_a_form_is_filled_and_saved_without_claude(front):
    r, uia, ex, ov = front(JOIN)
    said = r("이름 김민수, 전화번호 010-1234-5678, 남자, 약관 동의로 채우고 저장해줘")
    assert uia.invoked == [("이름 *", "김민수"), ("휴대폰 번호 (필수)", "010-1234-5678"), "남", "[필수] 이용약관에 동의합니다", "저장"] and "저장 누름" in said and not ov.confirms


def test_what_is_on_already_stays_on(front):
    r, uia, _, _ = front(EN)
    assert r("이름은 Kim으로 적고 Subscribe to news 체크해줘") and uia.invoked == [("Full name", "Kim")]


def test_the_first_part_is_done_and_the_rest_is_claudes(front):
    from triple.reflex import Handoff

    r, uia, _, _ = front(SHOP)
    said = r("여기서 무선 마우스를 검색해서 가장 싼 걸 장바구니에 담아줘")
    assert isinstance(said, Handoff) and "already did: “무선 마우스” 검색" in said and "'가장 싼 걸 장바구니에 담아줘'" in said.note
    assert uia.invoked == [("상품 검색", "무선 마우스"), "검색"]


def test_what_cannot_be_taken_back_still_asks(front):
    r, uia, _, ov = front(MAIL, approve=False)
    r("제목은 회의로 적고 보내기 눌러줘")
    assert len(ov.confirms) == 1 and "보내기" not in uia.invoked


@pytest.mark.parametrize("where, text, name", [
    (page("<편지쓰기>", "메일 검색"), "받는 사람 kim@example.com, 제목 회의, 내용은 '내일 봐요'로 편지를 써줘. 보내지는 마", "편지쓰기"),
    (page("<Compose>", "Search mail"), "a@b.co한테 제목 안녕, 내용 잘 지내라고 메일 써줘", "Compose"), (page("<메일 쓰기>", "<작성>"), "제목 회의, 내용 내일 봐요로 메일 써줘", "메일 쓰기"),
    (page("<새 일정>"), "일정 제목 회의, 날짜 3월 5일로 적어줘", None),  # "일정 제목": not how a field is called
    (page("<편지쓰기>", "<메일쓰기>"), "제목 회의, 내용 내일 봐요로 메일 써줘", None), (page("<편지쓰기>"), "재미있는 편지 써줘", None), (page("<편지쓰기>"), "엄마한테 메일 써줘", None),
    (page("<편지쓰기>"), "이름 김민수, 나이 30으로 적어줘", None), (page("<보내기>"), "제목 회의, 내용 내일 봐요로 메일 써줘", None)])
def test_what_opens_the_fields(where, text, name):
    from triple.onpage import opener

    hit = opener(text, where)
    assert (hit and hit.name) == name


def shown(sentence, things):
    steps = fit(sentence, things)
    return None if steps is None else [(kind, *[getattr(w, "name", w) for w in what]) for kind, *what in steps]


@pytest.mark.parametrize("sentence, things, steps", [
    ("이름 김민수 전화번호 010-1234-5678 넣고 저장해줘", JOIN, [("fill", "이름 *", "김민수"), ("fill", "휴대폰 번호 (필수)", "010-1234-5678"), ("press", "저장")]),
    ("제목은 안녕하세요 내용은 잘 지내시죠로 써줘", MAIL, [("fill", "제목", "안녕하세요"), ("fill", "편지 본문", "잘 지내시죠")]),
    ("제목 '회의 안내' 내용 '내일 봐요' 적어줘", MAIL, [("fill", "제목", "회의 안내"), ("fill", "편지 본문", "내일 봐요")]),
    ("이름은 김민수 성별은 여자 채워줘", JOIN, [("fill", "이름 *", "김민수"), ("tick", "여", True)]),
    ("제목 회의 내용 정리 적어줘", MAIL, None),  # a title of these words, or a title and a text
    ("제목은 회의고 내용은 내일 봐요 써줘", MAIL, None), ("제목은 최고로 내용은 안녕으로 써줘", MAIL, None),
    ("내용에 회의 제목 변경 써줘", MAIL, [("fill", "편지 본문", "회의 제목 변경")]),
    ("생일은 2000년 3월 5일로 해줘", JOIN, [("fill", "생년월일", "2000년 3월 5일")]), ("수량 3개로 해줘", SHOP, [("fill", "수량", "3")]),
    ("받는 사람 이메일은 kim@a.co로 써줘", MAIL, None), ("내용에 이름은 김민수입니다 써줘", MAIL, [("fill", "편지 본문", "이름은 김민수입니다")]),
    ("제목은 파란색으로 해줘", MAIL, None), ("이름은 굵게로 해줘", JOIN, None),
    ("장바구니에 담아줘", SHOP, [("press", "장바구니 담기")]), ("저장해줘", JOIN, [("press", "저장")]), ("취소해줘", JOIN, [("press", "취소")]),
    ("구매해줘", SHOP, None), ("검색해줘", SHOP, None), ("장바구니 확인해줘", SHOP, None), ("이거 저장해줘", JOIN, None), ("임시 저장해줘", MAIL, [("press", "임시저장")])])
def test_two_fields_without_a_comma_and_buttons_by_what_they_do(sentence, things, steps):
    assert shown(sentence, things) == steps


@pytest.mark.parametrize("sentence", """제목 다시 써줘|제목 좀 멋있게 써줘|제목은 짧게 써줘|제목 앞에 [공지] 넣어줘|제목 뒤에 느낌표 넣어줘|내용 끝에 감사합니다 넣어줘|제목 글꼴 바꿔줘|내용을 표로 바꿔줘|내용에 링크 넣어줘|내용에 사진 넣어줘
이름은 나중에 채워줘|이름 옆에 적어줘|직업은 학생이 아니라 회사원으로 골라줘|이름은 김민수 말고 이민수로 써줘|수량은 두 배로 해줘|이름이랑 전화번호 채워줘|이름은 그대로 두고 저장해줘|내용 좀 더 길게 써줘|이름 순으로 정렬해줘""".replace("\n", "|").split("|"))
def test_how_or_where_is_not_written_into_the_field(sentence):
    from triple.sentences import understand

    assert fit(sentence, JOIN) is None and fit(sentence, MAIL) is None and fit(sentence, SHOP) is None and not understand(sentence)


def test_the_same_words_when_they_are_meant():
    assert shown("제목은 '다시'로 써줘", MAIL) == [("fill", "제목", "다시")] and shown("제목은 다시라고 써줘", MAIL) == [("fill", "제목", "다시")]
    for words in ("나중에 봐요라고", "나중에 봐요", "이따 갈게", "잘 지내시죠", "30분 뒤에 도착해요", "앞으로 잘 부탁드려요"):
        assert shown(f"내용에 {words} 써줘", MAIL) == [("fill", "편지 본문", words.removesuffix("라고"))], words


def test_two_fields_are_not_one_where_the_window_is_not_seen():
    from triple.sentences import understand

    assert understand("제목은 안녕하세요 내용은 잘 지내시죠라고 적어줘") is None
    assert understand("이름은 김하나, 전화는 010이라고 적어줘") is None or understand("이름은 김하나, 주소는 서울이라고 적어줘") == [("fill", "이름", "김하나"), ("fill", "주소", "서울")]
