package app.triple.phone;

import android.accessibilityservice.AccessibilityService;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** What Triple shows over the other apps: 멈춤 while a PC works here, and the card that asks before something final. */
final class Shown {
    private static final int[] CORNERS = {Gravity.TOP | Gravity.END, Gravity.BOTTOM | Gravity.END, Gravity.TOP | Gravity.START, Gravity.BOTTOM | Gravity.START};
    private static final long LINGERS = 10_000, NOT_YET = 600; // a press that was meant for the app below is no answer

    private static final String WORKS = "■ 멈춤";

    private final AccessibilityService service;
    private final WindowManager windows;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable stop, gone = this::hideChip;
    private Button chip;
    private int corner;
    private volatile Rect place; // of the chip, on the screen
    private View card;
    private volatile CountDownLatch asked;
    private volatile String answer;

    Shown(AccessibilityService service, Runnable stop) {
        this.service = service;
        this.stop = stop;
        windows = service.getSystemService(WindowManager.class);
    }

    // 멈춤 --------------------------------------------------------------------------------------------------
    /** A PC reads or works here now: it can be seen, and stopped. */
    void working() {
        ui.post(() -> {
            ui.removeCallbacks(gone);
            ui.postDelayed(gone, LINGERS);
            if (chip != null) {
                if (!WORKS.contentEquals(chip.getText())) chip.setText(WORKS); // it was stopped, and this is the next request
                return;
            }
            chip = button(WORKS, R.color.stop, R.color.on_stop, () -> {
                chip.setText("멈췄어요");
                ui.removeCallbacks(gone);
                ui.postDelayed(gone, 2500);
                stop.run();
            });
            chip.setContentDescription("Triple 멈춤");
            chip.addOnLayoutChangeListener((v, a, b, c, d, e, f, g, h) -> v.post(this::placed));
            add(chip, at(corner));
        });
    }

    private void placed() {
        if (chip == null) return;
        int[] xy = new int[2];
        chip.getLocationOnScreen(xy);
        place = new Rect(xy[0], xy[1], xy[0] + chip.getWidth(), xy[1] + chip.getHeight());
        tell("stop", chip);
    }

    /** Where the PC is about to touch, the button must not be: it would stop itself, and never reach what is below. */
    void outOfTheWay(float x, float y) {
        Rect p = place;
        if (p == null) return;
        Rect wide = new Rect(p);
        wide.inset(-dp(12), -dp(12));
        if (!wide.contains((int) x, (int) y)) return;
        CountDownLatch moved = new CountDownLatch(1);
        ui.post(() -> {
            corner = (corner + 1) % CORNERS.length;
            if (chip != null) windows.updateViewLayout(chip, at(corner));
            ui.postDelayed(moved::countDown, 120);
        });
        await(moved, 1000);
    }

    private WindowManager.LayoutParams at(int corner) {
        WindowManager.LayoutParams p = params();
        p.gravity = CORNERS[corner];
        p.x = dp(8);
        p.y = dp(72);
        return p;
    }

    private void hideChip() {
        if (chip != null) remove(chip);
        chip = null;
        place = null;
    }

    // the card ----------------------------------------------------------------------------------------------
    boolean asking() {
        return asked != null;
    }

    /** Shows the card; `false` when one is there already. */
    synchronized boolean ask(String title, String body, String yes) {
        if (asked != null) return false;
        answer = "late";
        asked = new CountDownLatch(1);
        ui.post(() -> {
            LinearLayout box = new LinearLayout(service);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(dp(20), dp(18), dp(20), dp(16));
            box.setBackground(round(R.color.back, 20));
            box.addView(text("Triple이 물어봐요", 13, R.color.muted));
            box.addView(text(title, 19, R.color.ink));
            if (!body.isBlank()) box.addView(text(body, 15, R.color.muted));
            LinearLayout row = new LinearLayout(service);
            row.setPadding(0, dp(16), 0, 0);
            long since = System.currentTimeMillis();
            Button no = button("하지 않기", R.color.card, R.color.ink, () -> answered("no"));
            Button go = button(yes, R.color.live, R.color.on_live, () -> {
                if (System.currentTimeMillis() - since > NOT_YET) answered("yes");
            });
            for (Button b : new Button[] {no, go}) {
                LinearLayout.LayoutParams half = new LinearLayout.LayoutParams(0, dp(52), 1);
                half.setMargins(b == go ? dp(5) : 0, 0, b == no ? dp(5) : 0, 0);
                b.setFilterTouchesWhenObscured(true); // not with something of another app drawn over it
                row.addView(b, half);
            }
            box.addView(row);
            card = box;
            WindowManager.LayoutParams p = params();
            p.width = Math.min(service.getResources().getDisplayMetrics().widthPixels - dp(24), dp(420));
            p.gravity = Gravity.CENTER;
            if (!add(box, p)) answered("late");
            box.post(() -> {
                tell("no", no);
                tell("yes", go);
            });
        });
        return true;
    }

    /** "yes", "no", "late" (nobody pressed), or what `answered` was given. */
    String waitFor(long ms) {
        CountDownLatch a = asked;
        if (a == null) return "late";
        await(a, ms);
        String said = answer;
        ui.post(() -> {
            if (card != null) remove(card);
            card = null;
        });
        asked = null;
        return said;
    }

    synchronized void answered(String how) {
        CountDownLatch a = asked;
        if (a == null || a.getCount() == 0) return;
        answer = how;
        a.countDown();
    }

    void close() {
        answered("late");
        ui.post(this::hideChip);
    }

    // parts ------------------------------------------------------------------------------------------------
    private static WindowManager.LayoutParams params() {
        return new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN, PixelFormat.TRANSLUCENT);
    }

    private boolean add(View v, WindowManager.LayoutParams p) {
        try {
            windows.addView(v, p);
            return true;
        } catch (RuntimeException e) { // the service is on its way out
            Log.w("Triple", "not shown", e);
            return false;
        }
    }

    private void remove(View v) {
        try {
            windows.removeView(v);
        } catch (RuntimeException ignored) { // it was not there
        }
    }

    private TextView text(String said, int size, int color) {
        TextView t = new TextView(service);
        t.setText(said);
        t.setTextSize(size);
        t.setTextColor(service.getColor(color));
        t.setPadding(0, dp(4), 0, dp(2));
        t.setMaxLines(12);
        t.setEllipsize(android.text.TextUtils.TruncateAt.END); // that there is more is seen
        return t;
    }

    private Button button(String said, int back, int ink, Runnable then) {
        Button b = new Button(service);
        b.setText(said);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setTextColor(service.getColor(ink));
        b.setBackground(round(back, 14));
        b.setPadding(dp(14), 0, dp(14), 0);
        b.setStateListAnimator(null);
        b.setOnClickListener(v -> then.run());
        return b;
    }

    private GradientDrawable round(int color, int by) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(service.getColor(color));
        g.setCornerRadius(dp(by));
        return g;
    }

    private int dp(int n) {
        return Math.round(n * service.getResources().getDisplayMetrics().density);
    }

    private static void await(CountDownLatch l, long ms) {
        try {
            l.await(ms, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    static void tell(String what, View v) { // for scripts/phone_check.py, never in a release
        if (!BuildConfig.DEBUG) return;
        int[] xy = new int[2];
        v.getLocationOnScreen(xy);
        Log.i("Triple", "place " + what + " " + (xy[0] + v.getWidth() / 2) + " " + (xy[1] + v.getHeight() / 2));
    }
}
