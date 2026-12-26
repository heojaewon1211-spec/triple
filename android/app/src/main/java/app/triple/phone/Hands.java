package app.triple.phone;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.app.KeyguardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.PowerManager;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityNodeInfo.AccessibilityAction;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Triple's hands on this phone. The user turns it on in the settings of Android; while it is on, connected PCs are answered. */
public class Hands extends AccessibilityService {
    private static final int STILL = 100;

    static volatile Hands here; // null while it is off
    static volatile Runnable watching; // the app's own window

    Link link;
    Talk talk;
    private Eyes eyes, glance; // what the PC was told, and a look in between
    private Shown shown;
    private volatile String task = "", stopped; // the request the PC works on; the one the user stopped here
    private volatile long stoppedAt;
    private volatile long changed; // when the screen last did

    /** What went wrong, for the PC and its user. */
    private static final class Not extends Exception {
        Not(String why) { super(why); }
    }

    static void tell() {
        Runnable w = watching;
        if (w != null) w.run();
    }

    @Override protected void onServiceConnected() {
        if (link != null) link.close();
        eyes = new Eyes(this);
        glance = new Eyes(this);
        if (talk == null) talk = new Talk(this);
        if (shown != null) shown.close();
        shown = new Shown(this, this::stop);
        link = new Link(this, this::answer, Hands::tell);
        link.start();
        here = this;
        tell();
    }

    /** 멈춤 on the phone: nothing more is done here for this request. One that names none is let go after a while. */
    private void stop() {
        stoppedAt = SystemClock.elapsedRealtime();
        stopped = task;
        shown.answered("stop");
    }

    private boolean isStopped(String of) {
        return of.equals(stopped) && (!of.isEmpty() || SystemClock.elapsedRealtime() - stoppedAt < 30_000);
    }

    private JSONObject answer(JSONObject asked) throws Exception {
        switch (asked.optString("do")) { // these do not wait for one another
            case "confirm": return confirm(asked);
            case "answered": // on the PC
                shown.answered("elsewhere");
                return new JSONObject().put("ok", true);
            case "wait": return talk.waitFor(asked.getString("pc"), asked.optLong("done"), asked.optInt("up", 25));
            case "take": return talk.piece(asked);
            case "tell": return talk.told(asked);
            case "put":
                if (isStopped(asked.optString("task"))) return new JSONObject().put("ok", false).put("stopped", true).put("error", "폰에서 멈춤을 눌렀어요.");
                return talk.put(asked);
            default: return act(asked);
        }
    }

    private JSONObject confirm(JSONObject asked) throws Exception {
        synchronized (this) { // nothing is being pressed while the card comes up, and nothing is until it is gone
            if (isLocked()) throw new Not("locked");
            task = asked.optString("task");
            if (isStopped(task)) return new JSONObject().put("ok", true).put("answer", "stop");
            if (!shown.ask(asked.optString("title"), asked.optString("body"), asked.optString("yes", "하기"))) throw new Not("one is asked already");
        }
        return new JSONObject().put("ok", true).put("answer", shown.waitFor(Math.max(1, Math.min(600, asked.optInt("up", 60))) * 1000L));
    }

    private boolean isLocked() {
        return getSystemService(KeyguardManager.class).isKeyguardLocked() || !getSystemService(PowerManager.class).isInteractive();
    }

    private synchronized JSONObject act(JSONObject asked) throws Exception {
        String what = asked.optString("do");
        if (what.equals("ping")) return link.about().put("ok", true);
        if (what.equals("apps")) return new JSONObject().put("ok", true).put("apps", apps());
        if (isLocked())
            throw new Not("폰이 잠겨 있거나 화면이 꺼져 있어요. 폰을 켜고 잠금을 풀어 주세요.");
        task = asked.optString("task");
        if (isStopped(task)) return new JSONObject().put("ok", false).put("stopped", true).put("error", "폰에서 멈춤을 눌렀어요.");
        if (shown.asking()) throw new Not("the user is being asked on the phone: nothing is pressed until they answer");
        shown.working();
        if (!what.equals("look") && !what.equals("key") && !what.equals("open")) {
            if (eyes.privateInSight()) throw new Not("돈이나 비밀번호를 다루는 앱이 떠 있어요. 그 앱은 폰 주인이 직접 써요.");
            AccessibilityNodeInfo front = getRootInActiveWindow();
            if (front != null && getPackageName().contentEquals(String.valueOf(front.getPackageName()))) throw new Not("Triple's own app is in front: it is the user's to press");
        }
        String before = "";
        if (!what.equals("look")) { // as it is right now, without touching the numbers the PC has
            glance.look(false);
            before = glance.seen;
            if (glance.has(asked.optString("until"))) asked.remove("until"); // it was there before: it would prove nothing
        }
        long began = SystemClock.uptimeMillis();
        switch (what) {
            case "look": break;
            case "press": press(asked); break;
            case "type": type(asked); break;
            case "swipe": swipe(asked); break;
            case "scroll": scroll(asked.optString("to")); break;
            case "key": key(asked.optString("key")); break;
            case "open": open(asked.optString("app")); break;
            default: throw new Not("unknown: " + what);
        }
        boolean old = BuildConfig.DEBUG && asked.optBoolean("old");
        if (!what.equals("look") && !old) settle(began, before, asked, what);
        if (!what.equals("look") && old) settle(began, what.equals("open") ? 1200 : 400);
        if (old && (what.equals("press") || what.equals("key"))) { // a new screen can take its time after the button has moved
            before = eyes.seen;
            for (eyes.look(false); eyes.seen.equals(before) && SystemClock.uptimeMillis() - began < 2000; eyes.look(false)) {
                long looked = SystemClock.uptimeMillis();
                while (changed < looked && SystemClock.uptimeMillis() - began < 2000) SystemClock.sleep(20);
                if (changed >= looked) settle(looked, 0);
            }
        }
        if (!what.equals("look")) clearCache(); // what is told is what is there, not what Android remembers of it
        JSONObject seen = eyes.look(asked.optBoolean("picture"));
        while (!seen.has("app") && !seen.optBoolean("own") && SystemClock.uptimeMillis() - began < 2500) { // between two screens there is none
            SystemClock.sleep(60);
            seen = eyes.look(asked.optBoolean("picture"));
        }
        return seen;
    }

    /**
     * Until what was done shows: the screen differs from before and is still, or `until`, a name the PC goes on with that was not there, has
     * come. Where nothing differs it is waited longer: a new screen can take its time after the button has moved.
     */
    private void settle(long began, String before, JSONObject asked, String what) throws JSONException {
        String until = asked.optString("until"), app = what.equals("open") ? asked.optString("app") : "";
        int quiet = BuildConfig.DEBUG ? asked.optInt("still", STILL) : STILL;
        long looked = 0, most = what.equals("press") || what.equals("key") ? 2000 : what.equals("open") ? 1200 : 400;
        boolean differs = false;
        for (long now; (now = SystemClock.uptimeMillis()) < began + 3000; SystemClock.sleep(15)) {
            if (changed >= looked && now - looked >= 40) {
                looked = now;
                glance.look(false);
                differs = !glance.seen.equals(before);
                if (glance.has(until) && (app.isEmpty() || glance.app.equals(app))) return;
            }
            long still = now - Math.max(changed, began);
            if (changed >= looked) continue;
            if (differs || !app.isEmpty() && glance.app.equals(app) && !glance.things.isEmpty() ? still > quiet // (it was open already)
                : now - began > most || still > (most == 400 && changed > began ? 220 : 900)) return;
        }
    }

    /** Until nothing changes any more; what has not begun to change after `begins` ms does not. */
    private void settle(long began, long begins) {
        long end = began + 3000;
        while (SystemClock.uptimeMillis() < end) {
            long now = SystemClock.uptimeMillis();
            if (changed > began ? now - changed > 220 : now - began > begins) return;
            SystemClock.sleep(20);
        }
    }

    // what it does -----------------------------------------------------------------------------------------
    /** The very thing the PC saw, if it is still there with the same name. */
    private Eyes.Thing thing(JSONObject asked) throws Not {
        int n = asked.optInt("n");
        if (asked.optInt("stamp") != eyes.stamp || n < 1 || n > eyes.things.size()) throw new Not("the screen was read again since: look first");
        Eyes.Thing t = eyes.things.get(n - 1);
        if (!t.node().refresh() || !t.node().isVisibleToUser()) throw new Not("it is not there any more: look again");
        String own = Eyes.ownName(t.node());
        if (!own.isEmpty() && !t.name().startsWith(own.length() > 200 ? own.substring(0, 200) : own)) throw new Not("it says something else now: look again");
        if (!t.node().isEnabled()) throw new Not("it cannot be pressed now (greyed out)");
        return t;
    }

    private void press(JSONObject asked) throws Not {
        boolean longer = asked.optBoolean("long");
        Eyes.Thing t = asked.has("n") ? thing(asked) : null;
        if (t != null && !asked.has("x")) {
            AccessibilityNodeInfo n = t.node();
            for (int i = 0; n != null && i < 6; i++, n = n.getParent()) {
                if (longer ? !n.isLongClickable() : !n.isClickable()) continue;
                if (n.performAction(longer ? AccessibilityNodeInfo.ACTION_LONG_CLICK : AccessibilityNodeInfo.ACTION_CLICK)) return;
                break;
            }
            Rect r = new Rect();
            t.node().getBoundsInScreen(r);
            if (!r.intersect(0, 0, eyes.wide, eyes.high)) throw new Not("it is outside the screen: scroll first");
            touch(r.centerX(), r.centerY(), r.centerX(), r.centerY(), longer ? 700 : 60);
            return;
        }
        float x = onScreen(asked, "x"), y = onScreen(asked, "y");
        touch(x, y, x, y, longer ? 700 : 60);
    }

    private float onScreen(JSONObject asked, String key) throws Not {
        double v = asked.optDouble(key) / eyes.scale;
        int most = key.startsWith("x") ? eyes.wide : eyes.high;
        if (!(v >= 0 && v < most)) throw new Not("outside the screen");
        return (float) v;
    }

    private void touch(float x0, float y0, float x1, float y1, long ms) throws Not {
        shown.outOfTheWay(x0, y0);
        Path p = new Path();
        p.moveTo(x0, y0);
        if (x0 != x1 || y0 != y1) p.lineTo(x1, y1);
        CountDownLatch over = new CountDownLatch(1);
        boolean[] done = {false};
        boolean sent = dispatchGesture(new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(p, 0, ms)).build(),
            new GestureResultCallback() {
                @Override public void onCompleted(GestureDescription g) {
                    done[0] = true;
                    over.countDown();
                }

                @Override public void onCancelled(GestureDescription g) {
                    over.countDown();
                }
            }, null);
        try {
            if (sent && over.await(ms + 3000, TimeUnit.MILLISECONDS) && done[0]) return;
        } catch (InterruptedException ignored) { // it is said below
        }
        throw new Not("the touch was not taken: someone is touching the phone, perhaps");
    }

    private void type(JSONObject asked) throws Not {
        AccessibilityNodeInfo n = asked.has("n") ? thing(asked).node() : findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (n == null || !n.isEditable()) throw new Not("no field to write in: press one first");
        if (Eyes.isSecret(n)) throw new Not("a password is typed by the user");
        String text = asked.optString("text");
        if (!text.isEmpty() || asked.optBoolean("clear")) {
            if (!n.isFocused()) n.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
            String before = n.isShowingHintText() || n.getText() == null ? "" : n.getText().toString();
            String whole = asked.optBoolean("add") ? before + text : text;
            Bundle b = new Bundle();
            b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, whole);
            if (!n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b)) throw new Not("this field takes no text this way");
            for (int i = 0; ; i++) {
                SystemClock.sleep(50);
                n.refresh();
                String now = n.getText() == null || n.isShowingHintText() ? "" : n.getText().toString();
                if (same(now, whole)) break;
                if (i == 14) throw new Not("it was written, but the field says: " + (now.length() > 80 ? now.substring(0, 80) : now));
            }
        }
        if (asked.optBoolean("enter") && !n.performAction(AccessibilityAction.ACTION_IME_ENTER.getId()))
            throw new Not("written, but this field has no Enter: press its button");
    }

    private static boolean same(String a, String b) { // numbers and dates are written with marks of their own
        return a.replaceAll("[\\s,.-]", "").equals(b.replaceAll("[\\s,.-]", ""));
    }

    private void swipe(JSONObject asked) throws Not {
        touch(onScreen(asked, "x0"), onScreen(asked, "y0"), onScreen(asked, "x1"), onScreen(asked, "y1"), Math.max(100, Math.min(2000, asked.optLong("ms", 300))));
    }

    /** What lies further down, up, left or right comes into view. */
    private void scroll(String to) throws Not {
        AccessibilityAction way = switch (to) {
            case "down" -> AccessibilityAction.ACTION_SCROLL_DOWN;
            case "up" -> AccessibilityAction.ACTION_SCROLL_UP;
            case "left" -> AccessibilityAction.ACTION_SCROLL_LEFT;
            case "right" -> AccessibilityAction.ACTION_SCROLL_RIGHT;
            default -> throw new Not("scroll down, up, left or right");
        };
        boolean flat = to.equals("left") || to.equals("right"), on = to.equals("down") || to.equals("right");
        AccessibilityNodeInfo best = null;
        long size = 0;
        AccessibilityNodeInfo root = getRootInActiveWindow();
        java.util.ArrayDeque<AccessibilityNodeInfo> line = new java.util.ArrayDeque<>();
        if (root != null) line.add(root);
        for (int i = 0; !line.isEmpty() && i < 3000; i++) {
            AccessibilityNodeInfo n = line.poll();
            if (!n.isVisibleToUser()) continue;
            Rect r = new Rect();
            n.getBoundsInScreen(r);
            List<AccessibilityAction> can = n.getActionList();
            boolean turns = can.contains(way) || !flat && can.contains(on ? AccessibilityAction.ACTION_SCROLL_FORWARD : AccessibilityAction.ACTION_SCROLL_BACKWARD)
                && !can.contains(AccessibilityAction.ACTION_SCROLL_LEFT) && !can.contains(AccessibilityAction.ACTION_SCROLL_RIGHT);
            if (turns && (long) r.width() * r.height() > size) {
                best = n;
                size = (long) r.width() * r.height();
            }
            for (int c = 0; c < n.getChildCount(); c++) if (n.getChild(c) != null) line.add(n.getChild(c));
        }
        if (best != null) {
            int id = best.getActionList().contains(way) ? way.getId() : on ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD;
            if (best.performAction(id)) return;
        }
        float w = eyes.wide, h = eyes.high, far = on ? 0.75f : 0.3f, near = on ? 0.3f : 0.75f;
        if (flat) touch(w * far, h * 0.5f, w * near, h * 0.5f, 300);
        else touch(w * 0.5f, h * far, w * 0.5f, h * near, 300);
    }

    private void key(String key) throws Not {
        int action = switch (key) {
            case "back" -> GLOBAL_ACTION_BACK;
            case "home" -> GLOBAL_ACTION_HOME;
            case "recents" -> GLOBAL_ACTION_RECENTS;
            case "notifications" -> GLOBAL_ACTION_NOTIFICATIONS;
            default -> throw new Not("keys: back, home, recents, notifications");
        };
        if (!performGlobalAction(action)) throw new Not("Android did not take it");
    }

    private JSONArray apps() throws JSONException {
        PackageManager pm = getPackageManager();
        JSONArray out = new JSONArray();
        for (ResolveInfo i : pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0))
            if (!i.activityInfo.packageName.equals(getPackageName()))
                out.put(new JSONObject().put("name", String.valueOf(i.loadLabel(pm))).put("app", i.activityInfo.packageName));
        return out;
    }

    private void open(String app) throws Not {
        Intent go = getPackageManager().getLaunchIntentForPackage(app);
        if (eyes.isPrivate(app)) throw new Not("돈이나 비밀번호를 다루는 앱은 폰 주인이 직접 써요.");
        if (go == null) throw new Not("no such app: " + app);
        startActivity(go.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (!getPackageName().contentEquals(event.getPackageName() == null ? "" : event.getPackageName())) changed = SystemClock.uptimeMillis();
    }

    @Override public void onInterrupt() {}

    @Override public void onDestroy() {
        here = null;
        if (link != null) link.close();
        if (shown != null) shown.close();
        if (talk != null) talk.close();
        tell();
        super.onDestroy();
    }
}
