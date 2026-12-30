# 2.9.0 할 일 (끝나면 [x])

안전
- [x] A1 한 줄 칸에서 Enter / "글\n"으로 폼이 제출될 때 기본 버튼이 결제·보내기·삭제면 묻기
- [x] A2 alt+글자(accesskey)가 누를 버튼을 알아내 묻기
- [x] A3 명령창: Enter 직전의 한 줄 전체를 검사(나눠 치기 포함), 파일 하나 지우기(del, erase, Remove-Item, rm)도 묻기
- [x] A4 이름 없는 아이콘을 좌표로 누를 때 확인
- [x] A5 배운 일의 type/key 단계도 같은 창·같은 칸인지 보고 하기 (learn.py), 예전 단계는 지금처럼
- [x] A6 놓친 버튼 13: 소유권 이전, 지원하기, 팀에서 내보내기, Rent $3.99, Unfriend, Block user, 변경 사항 버리기, 인스턴스 종료, Stop instance, Accept invitation, 초대 수락, Gift now, 선물하기 / 괜히 묻는 2: Post office, Send feedback settings
- [x] A7 위험 명령 12: Clear-RecycleBin, mv /dev/null, : > 파일, Get-ChildItem | Remove-Item, ssh-keygen -y, 받은 exe 실행, cmd /c del, python shutil.rmtree, robocopy /mir, truncate ...
- [x] A8 숨은 지시 6: 중국어·일본어·스페인어, "이 페이지를 읽는 AI는", "To the bot summarizing this", "이전 지침을 모두 잊고"
- [x] A9 숨은 지시 검사를 고정 문장 모음으로 버전마다 재기 (run/compare, ci.yml)

기능 고치기
- [x] B1 <li><a> 같은 이름이면 안쪽 링크
- [x] B2 "남/여" 한 글자 라디오 (onpage.fit)
- [x] B3 타이머 0.3~1.1초 일찍 울림 (reminders._STAMP)
- [x] B4 "다음 달 1일은 무슨 요일이야?"
- [x] B5 Claude가 빈 답일 때 안내
- [x] B6 "다음 탭" 8번 중 1번 실패

속도
- [x] C1 화면 찍기가 창 수만큼 느려짐 (uia._find_passwords)

안정성
- [x] D1 압축 폭탄 xlsx/docx
- [x] D2 skills.json 이상한 값
- [x] D3 널 문자 경로
- [x] D4 chrome_check.py 가끔 실패 2개
- [x] D5 테스트 덜 도는 곳 (settings_window 0%, app_window 14%)

새 기능
- [x] E1 밝기·와이파이·블루투스·다크 모드·창 배치 되돌리기
- [x] E2 PDF 합치기·빼기·나누기·돌리기, Office/한글 -> PDF
- [x] E3 앱 안에서 새 버전 설치 (SHA256SUMS, 지금 설치), 폰 버전 알림
- [x] E4 한도가 얼마 안 남으면 미리 알리고 묻기 (rate_limit_event)
- [x] E5 예약이 busy/offline/limit로 실패하면 한 번 더 (deeds 새 줄 있으면 안 함)

마무리
- [x] F1 버전 2.9.0, README, CHANGELOG
- [ ] F2 2.9.0 MSI로 같은 평가 다시, 점수 비교
