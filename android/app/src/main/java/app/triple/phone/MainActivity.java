package app.triple.phone;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** The one window: is it on, which PCs, and the code to connect one. */
public class MainActivity extends Activity {
    private final Handler main = new Handler(Looper.getMainLooper());
    private LinearLayout page;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(20), dp(28), dp(20), dp(28));
        ScrollView all = new ScrollView(this);
        all.addView(page);
        all.setFillViewport(true);
        all.setFitsSystemWindows(true); // the app is drawn under the bars of the system
        all.setDefaultFocusHighlightEnabled(false);
        setContentView(all);
    }

    private static final String NEAR = android.Manifest.permission.ACCESS_LOCAL_NETWORK;
    private boolean asked;

    @Override protected void onResume() {
        super.onResume();
        Hands.watching = () -> main.post(this::paint);
        paint();
    }

    @Override protected void onPause() {
        Hands.watching = null;
        main.removeCallbacksAndMessages(null);
        Hands hands = Hands.here;
        if (hands != null) hands.link.noCode(); // shown only while someone looks at it
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        super.onPause();
    }

    private void paint() {
        page.removeAllViews();
        Hands hands = Hands.here;
        text("Triple", 28, R.color.ink, true, 0);
        if (hands == null) {
            text("먼저 접근성에서 Triple을 켜 주세요. 그래야 PC의 트리플이 이 폰의 화면을 읽고 눌러요.", 16, R.color.ink, false, 12);
            button("접근성 설정 열기", true, () -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
            text("켜지지 않고 \"제한된 설정\"이라고 나오면 앱 정보를 열고, 오른쪽 위 점 세 개에서 \"제한된 설정 허용\"을 눌러 주세요.", 14, R.color.muted, false, 20);
            button("앱 정보 열기", false, () -> startActivity(
                new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", getPackageName(), null))));
            return;
        }
        if (checkSelfPermission(NEAR) != PackageManager.PERMISSION_GRANTED) { // without it Android lets no PC of this Wi-Fi through
            LinearLayout card = card();
            add(card, "같은 와이파이의 PC와 이어지려면 로컬 네트워크 권한이 필요해요.", 15, R.color.ink, false, 0);
            button(card, "허용하기", true, () -> {
                if (asked && !shouldShowRequestPermissionRationale(NEAR)) // Android does not ask again by itself
                    startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", getPackageName(), null)));
                else requestPermissions(new String[] {NEAR}, 1);
                asked = true;
            });
        }
        if (!hands.link.pcs.all().isEmpty()) button("PC에 시키기", true, () -> startActivity(new Intent(this, AskActivity.class)));
        text(hands.link.connected() ? "PC와 이어져 있어요" : "켜져 있어요. PC를 기다려요", 16, R.color.live, true, 8);
        String code = hands.link.code();
        if (code != null) {
            LinearLayout card = card();
            String address = Link.address();
            add(card, "PC의 트리플 창에서 설정, 휴대폰 연결을 열고 이 코드를 적어 주세요.", 15, R.color.ink, false, 0);
            TextView shown = add(card, code.substring(0, 4) + " " + code.substring(4), 34, R.color.live, true, 12);
            shown.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
            shown.setGravity(Gravity.CENTER);
            shown.setContentDescription(String.join(" ", code.split("")));
            add(card, address.isEmpty() ? "와이파이에 연결해 주세요." : "이 폰의 주소: " + address, 14, R.color.muted, false, 12);
            add(card, "3분 동안, 한 번만 쓸 수 있어요. 다른 사람에게 알려주지 마세요.", 14, R.color.muted, false, 4);
            button("그만두기", false, () -> { hands.link.noCode(); paint(); });
            main.postDelayed(this::paint, 5000); // until it is used or over
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            button("PC 연결하기", hands.link.pcs.all().isEmpty(), () -> {
                getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                hands.link.showCode();
                paint();
            });
        }
        text("PC가 이 폰을 쓰는 동안 화면에 ■ 멈춤 버튼이 떠요. 보내기, 결제, 삭제는 먼저 물어보고, 은행 앱과 비밀번호는 건드리지 않아요.", 14, R.color.muted, false, 20);
        if (!hands.link.pcs.all().isEmpty()) text("연결한 PC", 18, R.color.ink, true, 28);
        for (Pcs.Pc pc : hands.link.pcs.all()) {
            LinearLayout card = card();
            add(card, pc.name(), 16, R.color.ink, true, 0);
            Button off = button(card, "연결 끊기", false, () -> new AlertDialog.Builder(this).setMessage(pc.name() + "의 연결을 끊을까요?")
                .setNegativeButton("취소", null).setPositiveButton("끊기", (d, w) -> { hands.link.forget(pc.id()); paint(); }).show());
            off.setContentDescription(pc.name() + " 연결 끊기");
        }
    }

    // small things -----------------------------------------------------------------------------------------
    private int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    private TextView text(String said, int size, int color, boolean bold, int above) {
        return add(page, said, size, color, bold, above);
    }

    private TextView add(LinearLayout in, String said, int size, int color, boolean bold, int above) {
        TextView t = new TextView(this);
        t.setText(said);
        t.setTextSize(size);
        t.setTextColor(getColor(color));
        t.setLineSpacing(dp(3), 1);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        in.addView(t, below(above));
        return t;
    }

    private LinearLayout card() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setPadding(dp(16), dp(16), dp(16), dp(16));
        c.setBackground(round(R.color.card));
        page.addView(c, below(12));
        return c;
    }

    private Button button(String said, boolean first, Runnable then) {
        return button(page, said, first, then);
    }

    private Button button(LinearLayout in, String said, boolean first, Runnable then) {
        Button b = new Button(this);
        b.setText(said);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setMinHeight(dp(52));
        b.setStateListAnimator(null);
        b.setTextColor(getColor(first ? R.color.on_live : R.color.ink));
        b.setBackground(round(first ? R.color.live : in == page ? R.color.card : R.color.back));
        b.setOnClickListener((View v) -> then.run());
        in.addView(b, below(12));
        return b;
    }

    private GradientDrawable round(int color) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(getColor(color));
        d.setCornerRadius(dp(14));
        return d;
    }

    private LinearLayout.LayoutParams below(int above) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        p.topMargin = dp(above);
        return p;
    }
}
