package app.triple.phone;

import java.util.regex.Pattern;

/** What stays the user's own, whatever the PC says: apps for money and passwords, and fields for secrets. */
final class Private {
    private static final Pattern APPS = Pattern.compile("bank|\\.toss|republica\\.toss|securities|upbit|bithumb|coinone|korbit|kakaopay|naverfinancial|payco|\\.spay|walletnfcrel"
        + "|paypal|revolut|venmo|coinbase|binance|shinhan|kbstar|hanapay|hanaskcard|nonghyup|cardapp|lottecard|hyundaicard|samsungcard|bccard"
        + "|onepassword|1password|bitwarden|lastpass|keepass|dashlane|samsungpass|authenticator", Pattern.CASE_INSENSITIVE);
    private static final Pattern NAMES = Pattern.compile("은행|뱅크|뱅킹|증권|카카오페이|네이버페이|삼성페이|페이코|업비트|빗썸|코인원|^토스$|^toss$|\\bbank(ing)?\\b"
        + "|(?<![A-Za-z])(신한|삼성|현대|롯데|국민|하나|우리|농협|비씨|씨티|NH|KB|BC)\\s*(pay|.{0,4}페이(?!퍼|지)|.{0,2}카드)|(samsung|google)\\s*(pay|wallet)|삼성\\s*월렛|비밀번호\\s*관리|삼성\\s*패스|\\bOTP\\b",
        Pattern.CASE_INSENSITIVE);
    private static final Pattern FIELDS = Pattern.compile("비밀\\s*번호|패스워드|암호|카드\\s*번호|보안\\s*코드|보안\\s*카드|주민\\s*(등록)?\\s*번호|passw(or)?d|passcode|card\\s*number"
        + "|(^|[^a-z])(pin|cvc|cvv|otp)([^a-z]|$)", Pattern.CASE_INSENSITIVE);

    private Private() {}

    static boolean app(String id, String name) {
        return APPS.matcher(id).find() || NAMES.matcher(name).find();
    }

    /** By what a field is called, or its name inside the app: a shown password is no password field to Android any more. */
    static boolean field(String name, String id) {
        return FIELDS.matcher(name).find() || FIELDS.matcher(id.substring(id.indexOf('/') + 1)).find();
    }
}
