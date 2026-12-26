package app.triple.phone;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class PrivateTest {
    @Test public void appsForMoneyAndPasswords() {
        String[][] own = {{"com.kbstar.kbbank", "KB스타뱅킹"}, {"viva.republica.toss", "토스"}, {"com.shinhan.sbanking", "신한 SOL뱅크"}, {"com.kakaobank.channel", "카카오뱅크"},
            {"com.kakaopay.app", "카카오페이"}, {"com.samsung.android.spay", "Samsung Wallet"}, {"com.google.android.apps.walletnfcrel", "Google Wallet"}, {"com.dunamu.exchange", "업비트"},
            {"com.kiwoom.heromts", "키움증권 영웅문S#"}, {"com.hyundaicard.appcard", "현대카드"}, {"com.x", "신한 SOL페이"}, {"com.x", "우리WON뱅킹"}, {"com.x8bit.bitwarden", "Bitwarden"}, {"com.x", "NH농협카드"}};
        for (String[] a : own) assertEquals(a[1], true, Private.app(a[0], a[1]));
        String[][] free = {{"com.kakao.talk", "카카오톡"}, {"com.android.settings", "설정"}, {"com.google.android.youtube", "YouTube"}, {"com.nhn.android.search", "네이버"},
            {"com.memo", "메모"}, {"com.x", "명함 카드 만들기"}, {"com.x", "토스트 레시피"}, {"com.coupang.mobile", "쿠팡"}, {"com.x", "포토카드"}, {"com.x", "하나님 말씀"}, {"com.x", "우리 가족 앨범"}};
        for (String[] a : free) assertEquals(a[1], false, Private.app(a[0], a[1]));
    }

    @Test public void fieldsForSecrets() {
        String[][] own = {{"비밀번호", ""}, {"새 비밀 번호 확인", ""}, {"Password", ""}, {"", "com.x:id/login_password"}, {"PIN", ""}, {"", "com.x:id/pin_entry"}, {"CVC", ""}, {"카드번호 입력", ""}, {"주민등록번호", ""}};
        for (String[] f : own) assertEquals(f[0] + f[1], true, Private.field(f[0], f[1]));
        String[][] free = {{"검색", "com.x:id/search"}, {"메시지 입력", ""}, {"Shipping address", "com.x:id/shipping"}, {"고정 메모", "com.x:id/pinned"}, {"전화번호", ""}, {"이름", ""}, {"Spinach recipe", ""}};
        for (String[] f : free) assertEquals(f[0] + f[1], false, Private.field(f[0], f[1]));
    }
}
