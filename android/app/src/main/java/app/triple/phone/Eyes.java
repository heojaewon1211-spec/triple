package app.triple.phone;

import android.accessibilityservice.AccessibilityService;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.hardware.HardwareBuffer;
import android.os.SystemClock;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * What is on the screen, as names and places and, when asked, a picture. What is written in a password field is never told,
 * and the picture has it black. Places are in a picture whose long side is at most 1280.
 */
final class Eyes {
    private static final int LONG_SIDE = 1280, MOST = 220, DEEP = 60;

    /** One thing on the screen, kept so that a press can find the very same one. */
    record Thing(AccessibilityNodeInfo node, String name, Rect place) {}

    private final AccessibilityService service;
    final List<Thing> things = new ArrayList<>(); // of the last look, by their numbers
    int stamp; // which look that was
    float scale = 1; // from the screen to the picture
    int wide, high; // the screen
    String app = ""; // in front
    String seen = ""; // all of the last look, to tell whether another one differs
    private final List<Rect> secrets = new ArrayList<>();
    private int visited;
    private final java.util.Map<String, Boolean> ownApps = new java.util.HashMap<>();

    Eyes(AccessibilityService service) {
        this.service = service;
    }

    JSONObject look(boolean picture) throws JSONException {
        things.clear();
        secrets.clear();
        stamp++;
        visited = 0;
        DisplayMetrics m = new DisplayMetrics();
        service.getSystemService(WindowManager.class).getDefaultDisplay().getRealMetrics(m);
        wide = m.widthPixels;
        high = m.heightPixels;
        scale = Math.min(1f, LONG_SIDE / (float) Math.max(wide, high));
        JSONArray rows = new JSONArray();
        JSONObject out = new JSONObject();
        List<Rect> over = new ArrayList<>(); // what stands above the window being read
        boolean keyboard = false, own = false;
        for (AccessibilityWindowInfo w : service.getWindows()) { // the topmost first
            int type = w.getType();
            Rect place = new Rect();
            w.getBoundsInScreen(place);
            if (type == AccessibilityWindowInfo.TYPE_INPUT_METHOD) {
                keyboard = true;
                continue;
            }
            if (type != AccessibilityWindowInfo.TYPE_APPLICATION && type != AccessibilityWindowInfo.TYPE_SYSTEM) continue;
            if (type == AccessibilityWindowInfo.TYPE_SYSTEM && place.height() < high * 0.15f) continue; // the clock, the three keys
            if (over.stream().anyMatch(r -> Rect.intersects(r, place))) continue; // behind a question or a menu
            AccessibilityNodeInfo root = w.getRoot();
            if (root == null) continue;
            over.add(place);
            String app = String.valueOf(root.getPackageName());
            if (isPrivate(app)) { // for money or passwords: neither read nor pictured
                out.put("bank", true);
                if (!out.has("app")) out.put("app", app).put("label", label(app));
                continue;
            }
            if (app.equals(service.getPackageName())) { // Triple itself is not Triple's to press
                own = true;
                continue;
            }
            if (!out.has("app")) out.put("app", app).put("label", label(app)).put("title", w.getTitle() == null ? "" : w.getTitle().toString());
            walk(root, rows, over.size(), app, 0);
        }
        out.put("ok", true).put("stamp", stamp).put("wide", Math.round(wide * scale)).put("high", Math.round(high * scale))
            .put("things", rows).put("keyboard", keyboard).put("own", own).put("cut", visited >= 4000 || things.size() >= MOST);
        app = out.optString("app");
        seen = app + out.optString("title") + keyboard + rows;
        if (picture && !out.has("bank")) {
            String taken = picture();
            if (taken != null) out.put("picture", taken);
        }
        return out;
    }

    /** Is something of that name there? As triple.phonehands compares them. */
    boolean has(String name) {
        String want = plain(name);
        return !want.isEmpty() && things.stream().anyMatch(t -> plain(t.name()).contains(want));
    }

    private static String plain(String s) {
        return s.replaceAll("[\\s_\\-·.]+", "").toLowerCase(java.util.Locale.ROOT);
    }

    boolean isPrivate(String app) {
        return ownApps.computeIfAbsent(app, a -> Private.app(a, label(a)) || BuildConfig.DEBUG && a.equals("com.google.android.deskclock")); // a stand-in for scripts/phone_check.py
    }

    private String label(String app) {
        try {
            android.content.pm.PackageManager pm = service.getPackageManager();
            return String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(app, 0)));
        } catch (android.content.pm.PackageManager.NameNotFoundException e) {
            return "";
        }
    }

    /** Is an app for money or passwords anywhere on the screen? */
    boolean privateInSight() {
        for (AccessibilityWindowInfo w : service.getWindows()) {
            AccessibilityNodeInfo root = w.getType() == AccessibilityWindowInfo.TYPE_APPLICATION ? w.getRoot() : null;
            if (root != null && isPrivate(String.valueOf(root.getPackageName()))) return true;
        }
        return false;
    }

    /** What is written in it is nobody's but the user's. */
    static boolean isSecret(AccessibilityNodeInfo n) {
        return n.isPassword() || n.isEditable() && Private.field(ownName(n), String.valueOf(n.getViewIdResourceName()));
    }

    /** Every such field on the screen, in all windows, for the picture. The keyboard shows the letter just typed as well. */
    private void findSecrets() {
        boolean typing = false;
        Rect keys = null;
        for (AccessibilityWindowInfo w : service.getWindows()) {
            if (w.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD) {
                w.getBoundsInScreen(keys = new Rect());
                continue;
            }
            java.util.ArrayDeque<AccessibilityNodeInfo> line = new java.util.ArrayDeque<>();
            if (w.getRoot() != null) line.add(w.getRoot());
            for (int i = 0; !line.isEmpty() && i < 20_000; i++) {
                AccessibilityNodeInfo n = line.poll();
                if (isSecret(n)) {
                    Rect r = new Rect();
                    n.getBoundsInScreen(r);
                    secrets.add(r);
                    typing |= n.isFocused();
                }
                for (int c = 0; c < n.getChildCount(); c++) if (n.getChild(c) != null) line.add(n.getChild(c));
            }
        }
        if (typing && keys != null) secrets.add(keys);
    }

    private void walk(AccessibilityNodeInfo n, JSONArray rows, int window, String app, int depth) throws JSONException {
        if (n == null || depth > DEEP || things.size() >= MOST || ++visited > 4000 || !n.isVisibleToUser()) return;
        Rect r = new Rect();
        n.getBoundsInScreen(r);
        boolean acts = n.isClickable() || n.isLongClickable() || n.isCheckable() || n.isEditable();
        boolean secret = isSecret(n);
        String name = ownName(n);
        if (acts && !n.isEditable()) {
            StringBuilder inside = new StringBuilder();
            gather(n, inside, 0); // a row of a list says what is in it
            if (name.isEmpty()) name = inside.toString().trim();
            else if (inside.length() > 0 && !inside.toString().contains(name)) name = name + ", " + inside.toString().trim();
        }
        if (r.width() > 1 && r.height() > 1 && (acts || !name.isEmpty())) {
            if (name.length() > 200) name = name.substring(0, 200) + "…";
            JSONObject row = new JSONObject().put("n", things.size() + 1).put("name", name).put("kind", kind(n)).put("w", window).put("app", app)
                .put("at", new JSONArray(new int[] {scaled(r.left), scaled(r.top), scaled(r.right), scaled(r.bottom)}));
            if (n.isEditable()) row.put("text", secret || n.isShowingHintText() || n.getText() == null ? "" : clip(n.getText()));
            if (secret) row.put("password", true);
            if (n.isCheckable()) row.put("on", n.isChecked());
            if (n.isSelected()) row.put("chosen", true);
            if (n.isFocused() && n.isEditable()) row.put("focus", true);
            if (!n.isEnabled()) row.put("off", true);
            if (acts) row.put("acts", true);
            rows.put(row);
            things.add(new Thing(n, name, new Rect(r)));
        }
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo c = n.getChild(i);
            if (c == null) continue;
            if (acts && !n.isEditable() && isOnlyText(c)) continue; // said with the thing it stands in
            walk(c, rows, window, app, depth + 1);
        }
    }

    /** The words of what stands inside and cannot be pressed by itself. */
    private void gather(AccessibilityNodeInfo n, StringBuilder into, int depth) {
        for (int i = 0; i < n.getChildCount() && depth < 12 && into.length() < 200; i++) {
            AccessibilityNodeInfo c = n.getChild(i);
            if (c == null || !c.isVisibleToUser() || c.isClickable() || c.isEditable() || c.isPassword()) continue;
            String said = ownName(c);
            if (!said.isEmpty()) into.append(into.length() > 0 ? ", " : "").append(said);
            gather(c, into, depth + 1);
        }
    }

    private boolean isOnlyText(AccessibilityNodeInfo n) {
        if (n.isClickable() || n.isLongClickable() || n.isCheckable() || n.isEditable() || n.isScrollable()) return false;
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo c = n.getChild(i);
            if (c != null && !isOnlyText(c)) return false;
        }
        return true;
    }

    private static String clip(CharSequence s) {
        return s.length() > 1000 ? s.subSequence(0, 1000) + "…" : s.toString();
    }

    static String ownName(AccessibilityNodeInfo n) {
        CharSequence s = n.getContentDescription();
        if (n.isEditable() || n.isPassword()) { // its label; what is written in it is told apart, a password never
            if (empty(s)) s = n.getHintText();
            if (empty(s) && n.getLabeledBy() != null) s = n.getLabeledBy().getText();
        } else if (empty(s)) {
            s = n.getText();
        }
        if (empty(s) && !n.isEditable()) s = n.getTooltipText();
        return empty(s) ? "" : s.toString().replaceAll("\\s+", " ").trim();
    }

    private static boolean empty(CharSequence s) {
        return s == null || s.toString().isBlank();
    }

    private static String kind(AccessibilityNodeInfo n) {
        String c = String.valueOf(n.getClassName());
        if (n.isEditable()) return "Edit";
        if (n.isCheckable()) return "CheckBox";
        if (c.endsWith("Button")) return "Button";
        if (n.isClickable()) return n.getCollectionItemInfo() != null ? "ListItem" : c.endsWith("TextView") || c.endsWith("ImageView") || n.getChildCount() == 0 ? "Button" : "ListItem";
        if (c.endsWith("ImageView") || c.endsWith("Image")) return "Image";
        return "Text";
    }

    private int scaled(int v) {
        return Math.round(v * scale);
    }

    /** The screen now, JPEG in base64, or null (Android refuses some, and more than one or two a second). */
    private String picture() {
        findSecrets();
        for (int i = 0; i < 4; i++) {
            CountDownLatch over = new CountDownLatch(1);
            Bitmap[] got = new Bitmap[1];
            int[] why = {0};
            service.takeScreenshot(Display.DEFAULT_DISPLAY, Runnable::run, new AccessibilityService.TakeScreenshotCallback() {
                @Override public void onSuccess(AccessibilityService.ScreenshotResult r) {
                    try (HardwareBuffer b = r.getHardwareBuffer()) {
                        Bitmap hard = Bitmap.wrapHardwareBuffer(b, r.getColorSpace());
                        got[0] = hard == null ? null : hard.copy(Bitmap.Config.ARGB_8888, true);
                    }
                    over.countDown();
                }

                @Override public void onFailure(int error) {
                    why[0] = error;
                    over.countDown();
                }
            });
            try {
                if (!over.await(4, TimeUnit.SECONDS)) return null;
            } catch (InterruptedException e) {
                return null;
            }
            if (got[0] != null) {
                findSecrets(); // as well where they are now: it may have moved meanwhile
                if (privateInSight()) return null;
                Canvas c = new Canvas(got[0]);
                Paint black = new Paint();
                black.setColor(Color.BLACK);
                for (Rect r : secrets) c.drawRect(r, black);
                Bitmap small = Bitmap.createScaledBitmap(got[0], Math.round(wide * scale), Math.round(high * scale), true);
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                small.compress(Bitmap.CompressFormat.JPEG, 70, out);
                return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
            }
            if (why[0] != AccessibilityService.ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT) return null;
            SystemClock.sleep(350);
        }
        return null;
    }
}
