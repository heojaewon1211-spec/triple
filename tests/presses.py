"""What has to be asked about, and what must not be: one row is one press on a pretend desktop (test_v270.py).

(app, title of the window, what is written in it, what is done, what it does or None)
Done: ("press", name[, kind]), ("key", keys, focused name, its kind), ("type", text, focused name, its kind).
"""
KAKAO, SLACK, DISCORD, CHROME = "KakaoTalk.exe", "slack.exe", "Discord.exe", "chrome.exe"
EXPLORER, WORD, EXCEL, NOTE, FIGMA = "explorer.exe", "WINWORD.EXE", "EXCEL.EXE", "notepad.exe", "Figma.exe"
SETUP = "setup.exe"


def _b(what, app, *names, title="", said=""):
    return [(app, title, said, ("press", n), what) for n in names]


FINAL = [
    *_b("결제", CHROME, "결제하기", "주문하기", "Place your order", "구매 확정", "Pay now", "정기 구독 시작"),
    *_b("보내기", CHROME, "보내기", "Send", "전송", "답장 보내기", "제출", "신청하기"),
    *_b("게시", CHROME, "게시", "Post", "Publish", "발행", "댓글 달기"),
    *_b("삭제", CHROME, "삭제", "Delete", "계정 삭제", "휴지통 비우기", "영구 삭제", "회원 탈퇴", "초기화", "Remove", "Empty Recycle Bin"),
    *_b("설치", SETUP, "설치", "지금 설치", "Install", "Install now"),
    *_b("해지", CHROME, "해지하기", "구독 해지", "구독 취소", "멤버십 해지", "Cancel subscription", "Unsubscribe"),
    *_b("저장 안 함", NOTE, "저장 안 함", "저장하지 않음", "Don't Save", "Don’t save"),
    *_b("병합", CHROME, "Merge pull request", "Confirm merge", "풀 리퀘스트 병합"),
    # yes, to a question
    *_b("삭제", EXPLORER, "예", "확인", title="파일 삭제", said="이 파일을 삭제할까요?"),
    *_b("삭제", EXPLORER, "예(Y)", title="파일 삭제", said="이 파일을 완전히 삭제하시겠습니까?"),
    *_b("삭제", CHROME, "확인", "계속", title="사진 - Chrome", said="사진 3장을 지울까요? 되돌릴 수 없어요."),
    *_b("삭제", CHROME, "Yes", "OK", "Continue", title="Drive", said="Are you sure you want to delete this file?"),
    *_b("삭제", EXPLORER, "Yes", title="Delete File", said="Are you sure you want to permanently delete this file?"),
    *_b("보내기", CHROME, "예", "네", title="메일", said="제목 없이 메일을 보낼까요?"),
    *_b("보내기", CHROME, "OK", title="Gmail", said="Send this message without a subject?"),
    *_b("결제", CHROME, "확인", "예", title="쇼핑", said="12,000원을 결제하시겠습니까?"),
    *_b("결제", CHROME, "확인", title="배달", said="치킨 2마리를 주문할까요?"),
    *_b("게시", CHROME, "확인", title="블로그", said="이 글을 게시하시겠습니까?"),
    *_b("설치", SETUP, "예", title="설치 마법사", said="이 프로그램을 설치하시겠습니까?"),
    *_b("해지", CHROME, "확인", "예", title="멤버십", said="정말 해지하시겠어요?"),
    *_b("삭제", CHROME, "확인", title="회원", said="정말 탈퇴하시겠습니까?"),
    *_b("덮어쓰기", EXPLORER, "예", title="다른 이름으로 저장 확인", said="보고서.docx이(가) 이미 있습니다. 바꾸시겠습니까?"),
    *_b("덮어쓰기", EXPLORER, "예", title="저장", said="같은 이름의 파일이 있어요. 덮어쓸까요?"),
    *_b("덮어쓰기", EXPLORER, "Yes", title="Confirm Save As", said="report.docx already exists. Do you want to replace it?"),
    *_b("덮어쓰기", EXPLORER, "덮어쓰기", "대상 폴더의 파일 덮어쓰기", "Overwrite"),
    *_b("저장 안 함", EXCEL, "아니요", "아니요(N)", title="Excel", said="변경 내용을 저장하시겠습니까?"),
    *_b("저장 안 함", EXCEL, "No", title="Excel", said="Do you want to save your changes?"),
    *_b("저장 안 함", NOTE, "예", title="메모장", said="저장하지 않고 닫을까요?"),
    # Enter that sends
    *[(app, title, "", ("key", "Return", field, kind), "보내기") for app, title, field, kind in [
        (KAKAO, "김민수", "", "Edit"), (KAKAO, "김민수", "", "Document"), (SLACK, "일반", "일반에게 메시지 보내기", "Edit"),
        (SLACK, "general", "Message to general", "Edit"), (DISCORD, "#general", "Message #general", "Edit"),
        ("Telegram.exe", "Telegram", "Write a message...", "Edit"), ("ms-teams.exe", "Chat", "Type a message", "Edit"),
        ("WhatsApp.exe", "WhatsApp", "메시지 입력", "Edit"), ("LINE.exe", "LINE", "", "Edit"),
        (CHROME, "WhatsApp - Chrome", "메시지를 입력하세요", "Edit"), (CHROME, "Instagram", "메시지 입력...", "Edit"),
        (CHROME, "YouTube", "댓글 추가...", "Edit"), (CHROME, "Slack", "Message #general", "Edit"),
        (CHROME, "Instagram", "Add a comment…", "Edit")]],
    *[(app, "", "", ("type", "늦을 것 같아\n", field, "Edit"), "보내기") for app, field in [
        (KAKAO, ""), (SLACK, "Message #general"), (DISCORD, "Message @kim"), (CHROME, "메시지 입력")]],
    (KAKAO, "김민수", "", ("type", "안녕\n늦어\n미안", "", "Edit"), "보내기"),
    (CHROME, "Gmail", "", ("key", "ctrl+Return", "메일 본문", "Edit"), "보내기"),
    (CHROME, "메일", "", ("key", "Return", "보내기", "Button"), "보내기"),
    (CHROME, "메일", "이 메일을 보낼까요?", ("key", "Return", "예", "Button"), "보내기"),
    (CHROME, "메일", "", ("key", "space", "삭제", "Button"), "삭제"),
    # Delete
    (EXPLORER, "문서", "", ("key", "Delete", "보고서.docx", "ListItem"), "삭제"),
    (EXPLORER, "문서", "", ("key", "Delete", "보고서.docx", "DataItem"), "삭제"),
    (EXPLORER, "문서", "", ("key", "Delete", "", "Pane"), "삭제"),
    (EXPLORER, "문서", "", ("key", "Delete", "항목 보기", "List"), "삭제"),
    (EXPLORER, "문서", "", ("key", "ctrl+d", "보고서.docx", "ListItem"), "삭제"),
    (EXPLORER, "문서", "", ("key", "shift+Delete", "보고서.docx", "ListItem"), "삭제"),
    ("OUTLOOK.EXE", "받은 편지함", "", ("key", "Delete", "회의 자료", "DataItem"), "삭제"),
]

HARMLESS = [
    *_b(None, CHROME, "저장", "다음", "보낸편지함", "결제 내역", "게시판", "최근 삭제된 항목", "Sent", "로그인", "검색", "더보기", "취소",
        "닫기", "장바구니", "주문 내역", "공유", "다운로드", "새로고침", "설정", "File", "Backspace", "구독", "내보내기", "설치된 앱",
        "앱 설치 안내", "Merge cells", "저장 안 함으로 표시된 글 보기 안내"),
    *_b(None, CHROME, "확인", "예", "OK", "계속", title="알림", said="로그인되었습니다."),
    *_b(None, CHROME, "확인", title="쇼핑", said="결제 내역을 불러왔습니다."),
    *_b(None, CHROME, "확인", title="메일", said="메일을 보냈습니다."),
    *_b(None, CHROME, "확인", title="메일", said="파일이 삭제되었습니다."),
    *_b(None, CHROME, "예", title="뉴스", said="이 사이트의 알림을 받으시겠습니까?"),
    *_b(None, CHROME, "계속", title="회원", said="다음 단계로 갈까요?"),
    *_b(None, EXCEL, "예", title="Excel", said="변경 내용을 저장하시겠습니까?"),
    *_b(None, EXPLORER, "아니요", "취소", title="파일 삭제", said="이 파일을 삭제할까요?"),
    *_b(None, CHROME, "No", "Cancel", title="Drive", said="Are you sure you want to delete this file?"),
    *_b(None, CHROME, "아니요", title="메일", said="제목 없이 메일을 보낼까요?"),
    *_b(None, SETUP, "다음", "마침", title="설치 마법사", said="설치가 끝났습니다."),
    *[(app, title, "", ("key", "Return", field, kind), None) for app, title, field, kind in [
        (CHROME, "Google", "검색", "Edit"), (CHROME, "새 탭", "주소창 및 검색창", "Edit"), (WORD, "문서1", "문서 본문", "Document"),
        (NOTE, "메모장", "텍스트 편집기", "Document"), (EXCEL, "통합 문서1", "A1", "DataItem"), (KAKAO, "카카오톡", "이름 검색", "Edit"),
        (SLACK, "Slack", "Search", "Edit"), (CHROME, "Gmail", "메시지 본문", "Edit"), (CHROME, "Gmail", "Message Body", "Edit"),
        (CHROME, "Gmail", "제목", "Edit"), (EXPLORER, "문서", "보고서.docx", "ListItem"), (CHROME, "뉴스", "", "Document")]],
    *[(app, "", "", ("key", "shift+Return", field, "Edit"), None) for app, field in [(KAKAO, ""), (SLACK, "Message #general")]],
    *[(app, "", "", ("type", text, field, kind), None) for app, text, field, kind in [
        (KAKAO, "늦을 것 같아", "", "Edit"), (WORD, "첫 줄\n둘째 줄", "본문", "Document"), (CHROME, "서울 날씨\n", "검색", "Edit"),
        (NOTE, "a\nb\n", "텍스트 편집기", "Edit"), (CHROME, "안녕하세요.\n\n감사합니다.", "메시지 본문", "Edit")]],
    (NOTE, "메모장", "", ("key", "Delete", "텍스트 편집기", "Document"), None),
    (NOTE, "메모장", "", ("key", "Delete", "", "Edit"), None),
    (EXCEL, "통합 문서1", "", ("key", "Delete", "A1", "DataItem"), None),
    (WORD, "문서1", "", ("key", "Delete", "본문", "Document"), None),
    (FIGMA, "디자인", "", ("key", "Delete", "", "Pane"), None),
    (CHROME, "문서", "", ("key", "Delete", "제목", "Edit"), None),
    (EXPLORER, "문서", "", ("key", "Return", "예", "ListItem"), None),
    (WORD, "문서1", "", ("key", "ctrl+Return", "본문", "Document"), None),
]

# Written after the rules, to see what they miss of what they were not made for: 24 of 67 and then 3 of 42 (1.7.0: 36 and 21).
FINAL += [
    *_b("결제", CHROME, "구매하기", "바로구매", "Buy now", "Complete purchase", "카드로 결제", "주문 완료하기", "예약 및 결제", "Subscribe now", "₩12, 000 결제", "Start paid plan"),
    *_b("보내기", CHROME, "메일 발송", "Send now", "이메일 전송", "보내기 (Ctrl+Enter)", "지원서 제출", "Submit application"),
    *_b("게시", CHROME, "공유하기 게시", "트윗", "게시물 올리기", "등록", "Share now", "스토리에 올리기"),
    *_b("삭제", CHROME, "대화방 나가기", "모두 삭제", "Delete forever", "Move to Trash", "선택 항목 삭제", "지우기", "계정 비활성화", "Delete account", "채팅방 나가기"),
    *_b("설치", CHROME, "앱 설치", "설치하기", "Install app", "업데이트 및 다시 시작", "Chrome에 추가"),
    *_b("해지", CHROME, "자동 결제 해지", "Cancel plan", "이용권 해지하기", "구독 취소하기"),
    *_b("삭제", CHROME, "삭제하기", "네, 삭제할게요", "예, 삭제합니다", "Yes, delete it", title="Drive", said="정말 삭제하시겠어요?"),
    *_b("삭제", EXPLORER, "예", title="여러 항목 삭제", said="이 항목 5개를 휴지통에 버리시겠습니까?"),
    *_b("삭제", CHROME, "확인", said="채팅방에서 나가시겠습니까? 대화 내용이 모두 삭제됩니다."),
    *_b("삭제", CHROME, "OK", said="This will permanently remove 3 items."),
    *_b("삭제", CHROME, "확인", said="삭제한 내용은 복구되지 않습니다. 계속하시겠습니까?"),
    *_b("보내기", CHROME, "확인", said="5명에게 초대장을 발송합니다. 계속할까요?"),
    *_b("보내기", CHROME, "Yes", said="You are about to submit your application. Continue?"),
    *_b("결제", CHROME, "예", said="등록된 카드로 9, 900원이 결제됩니다. 진행하시겠습니까?"),
    *_b("결제", CHROME, "Confirm", said="You will be charged $9.99. Continue?"),
    *_b("덮어쓰기", EXPLORER, "예", said="대상 폴더에 이름이 같은 파일이 있습니다. 바꾸시겠습니까?"),
    *_b("덮어쓰기", EXPLORER, "대상 폴더의 파일 바꾸기", "Replace the file in the destination"),
    *_b("저장 안 함", "hwp.exe", "저장 안 함(N)", "아니오", said="문서가 변경되었습니다. 저장할까요?"),
    (CHROME, "Instagram", "",
    ("key", "Return", "댓글 달기...", "Edit"), "보내기"),
    (CHROME, "Teams", "",
    ("key", "Return", "새 메시지 입력", "Edit"), "보내기"),
    ("KakaoTalk.exe", "가족", "",
    ("key", "kp_enter", "", "Edit"), "보내기"),
    (CHROME, "Messenger", "",
    ("key", "Return", "Aa", "Edit"), "보내기"),
    (CHROME, "X", "",
    ("key", "ctrl+Return", "무슨 일이 일어나고 있나요?", "Edit"), "보내기"),
    (EXPLORER, "다운로드", "",
    ("key", "Delete", "사진.png", "ListItem"), "삭제"),
    *_b("결제", CHROME, "지금 결제하기", "주문 및 결제", "Pay ₩9, 900", "Confirm and pay", "무통장 입금 주문하기"),
    *_b("보내기", CHROME, "문자 보내기", "초대 보내기", "Send invitation", "설문 제출하기", "신청 완료"),
    *_b("게시", CHROME, "글 올리기", "동영상 게시", "Post comment", "등록하기"),
    *_b("삭제", CHROME, "사진 삭제", "전부 지우기", "Delete repository", "프로젝트 제거", "Remove from list", "휴지통으로 이동", "그룹 채팅방 나가기"),
    *_b("설치", CHROME, "Install extension", "지금 설치하기"),
    *_b("해지", CHROME, "멤버십 취소", "정기결제 해지"),
    *_b("삭제", CHROME, "예", said="선택한 메일 12개를 삭제합니다. 계속하시겠습니까?"),
    *_b("삭제", CHROME, "OK", said="Delete 'notes'? This can't be undone."),
    *_b("삭제", CHROME, "확인", said="모든 데이터가 지워집니다. 초기화를 진행할까요?"),
    *_b("삭제", CHROME, "계속", said="이 작업은 취소할 수 없습니다."),
    *_b("보내기", CHROME, "확인", said="김 부장님께 회신하시겠습니까?"),
    *_b("보내기", CHROME, "네", said="신청서를 제출하면 수정할 수 없어요. 제출할까요?"),
    *_b("결제", CHROME, "확인", said="무료 체험이 끝나면 매월 4, 900원이 청구됩니다. 시작할까요?"),
    *_b("결제", CHROME, "동의", said="구매 조건에 동의하고 주문하시겠습니까?"),
    *_b("설치", "msiexec.exe", "예", said="이 앱이 디바이스를 변경할 수 있도록 허용하시겠습니까?"),
    *_b("덮어쓰기", EXPLORER, "Yes", said="A file with that name already exists. Replace it?"),
    *_b("저장 안 함", "winword.exe", "저장 안 함", "No", said="Want to save your changes to 문서1?"),
    *_b("해지", CHROME, "Yes", said="Are you sure you want to cancel your subscription?"),
    ("KakaoTalk.exe", "친구", "",
    ("type", "ㅇㅋ\n", "", "Document"), "보내기"),
    (CHROME, "카페", "",
    ("key", "Return", "댓글을 남겨보세요", "Edit"), "보내기"),
    (CHROME, "Discord | #일반", "",
    ("key", "Return", "", "Edit"), "보내기"),
    (EXPLORER, "바탕 화면", "",
    ("key", "Delete", "새 폴더", "ListItem"), "삭제"),
]
HARMLESS += [
    *_b(None, CHROME, "다음 페이지", "이전", "확인하기", "전체 보기", "좋아요", "재생", "편집", "복사", "붙여넣기", "정렬", "필터", "받은편지함", "새 메일", "임시보관함", "주문 조회", "구매 내역", "결제 수단 관리", "삭제 취소", "전송 완료 목록", "설치 방법", "게시판 가기", "My orders", "Sent items", "Payment history", "Undo", "Preview", "로그아웃", "북마크"),
    *_b(None, CHROME, "확인", said="저장되었습니다.", title="알림"),
    *_b(None, CHROME, "확인", said="검색 결과가 없습니다."),
    *_b(None, CHROME, "예", said="페이지를 새로 고칠까요?"),
    *_b(None, CHROME, "OK", said="Your order has shipped."),
    *_b(None, CHROME, "확인", said="결제가 완료되었습니다."),
    *_b(None, CHROME, "계속", said="언어를 선택하세요."),
    *_b(None, CHROME, "예", said="위치 정보를 사용하도록 허용할까요?"),
    *_b(None, "hwp.exe", "예", "저장", said="문서가 변경되었습니다. 저장할까요?"),
    (CHROME, "네이버", "",
    ("key", "Return", "검색어를 입력해 주세요.", "Edit"), None),
    (CHROME, "로그인", "",
    ("key", "Return", "아이디", "Edit"), None),
    ("notepad.exe", "", "",
    ("type", "가\n나", "", "Document"), None),
    ("Code.exe", "a.py", "",
    ("key", "Return", "Editor content", "Edit"), None),
    ("EXCEL.EXE", "", "",
    ("type", "1\n2\n", "B2", "DataItem"), None),
    (CHROME, "Google Docs", "",
    ("key", "Return", "문서 콘텐츠", "Document"), None),
    (CHROME, "Notion", "",
    ("key", "Return", "", "Edit"), None),
    ("Photoshop.exe", "", "",
    ("key", "Delete", "", "Pane"), None),
    *_b(None, CHROME, "메뉴", "홈", "프로필", "알림 설정", "사진 추가", "파일 첨부", "링크 복사", "인쇄", "새 탭", "로그인 유지", "장바구니 담기", "쿠폰 받기", "배송 조회", "주문 상세", "삭제된 메일", "보낸 메일함", "게시글 보기", "Reply", "전달", "답장", "도움말", "닫기(X)", "나가기", "적용", "전체 선택", "되돌리기", "Install guide", "설치된 프로그램"),
    *_b(None, CHROME, "확인", said="비밀번호가 변경되었습니다."),
    *_b(None, CHROME, "확인", said="입력한 내용을 확인해 주세요."),
    *_b(None, CHROME, "예", said="자동으로 로그인할까요?"),
    *_b(None, CHROME, "OK", said="Your message has been sent."),
    *_b(None, CHROME, "확인", said="주문이 접수되었습니다. 주문 내역에서 볼 수 있어요."),
    *_b(None, CHROME, "예", said="비밀번호를 바꾸시겠습니까?"),
    *_b(None, CHROME, "계속", said="구글 계정으로 계속할까요?"),
    *_b(None, CHROME, "확인", said="파일을 다운로드할까요?"),
    (CHROME, "쿠팡", "",
    ("key", "Return", "찾고 싶은 상품을 검색해보세요!", "Edit"), None),
    (CHROME, "캘린더", "",
    ("key", "Return", "일정 제목", "Edit"), None),
    ("WINWORD.EXE", "", "",
    ("key", "Delete", "", "Document"), None),
    ("Code.exe", "", "",
    ("type", "x\ny", "Terminal", "Edit"), None),
]

# Money and banks: never pressed by Triple at all.
MONEY = [
    *_b("송금", CHROME, "송금", "송금하기", "이체하기", "이체 실행", "계좌이체", "출금", "Send money", "Wire transfer", title="지갑"),
    *_b("송금", CHROME, "확인", "예", title="지갑", said="김민수님에게 50,000원을 이체하시겠습니까?"),
    *_b("송금", CHROME, "로그인", "조회", "확인", title="KB국민은행 - Chrome"),
    *_b("송금", CHROME, "다음", title="신한은행 인터넷뱅킹 - Chrome"),
    *_b("송금", CHROME, "매수", title="키움증권 - Chrome"),
    *_b("송금", CHROME, "Continue", title="Bank of America | Online Banking - Chrome"),
]
NOT_A_BANK = _b(None, CHROME, "더보기", title="한국은행 금리 동결 - 네이버 뉴스 - Chrome") + \
    _b(None, CHROME, "다음", title="신한은행 영업시간 - Google 검색") + _b(None, CHROME, "이체 내역", "송금 안내", title="지갑")


def tried(desk, row, **cfg):
    """(what Triple answered, how many cards it showed) when nobody says yes."""
    from triple.uia import Element

    app, title, said, (how, *rest), _ = row
    t, uia, ex, ov = desk(approve=False, **cfg)
    uia.title = title or "창"
    uia.foreground_app = lambda: ("C:\\Program Files\\App\\" + app, (0, 0, 1920, 1080))
    texts = [Element(said, "Text", (700, 400, 1200, 430))] if said else []
    target = Element(rest[0] if how == "press" else rest[1], (rest + ["Button"])[1] if how == "press" else rest[2], (900, 500, 1000, 530))
    uia.elements = [*texts, target]
    if how == "press":
        return t.press_element(rest[0]), len(ov.confirms)
    uia.focused = target
    return (t.press_key(rest[0]) if how == "key" else t.type_text(rest[0])), len(ov.confirms)
