package app.triple.phone;

import android.accessibilityservice.AccessibilityService;
import android.view.accessibility.AccessibilityEvent;
import org.json.JSONObject;

/** Triple's hands on this phone. The user turns it on in the settings of Android; while it is on, connected PCs are answered. */
public class Hands extends AccessibilityService {
    static volatile Hands here; // null while it is off
    static volatile Runnable watching; // the app's own window

    Link link;

    static void tell() {
        Runnable w = watching;
        if (w != null) w.run();
    }

    @Override protected void onServiceConnected() {
        if (link != null) link.close();
        link = new Link(this, this::answer, Hands::tell);
        link.start();
        here = this;
        tell();
    }

    private JSONObject answer(JSONObject asked) throws Exception {
        switch (asked.optString("do")) {
            case "ping": return link.about().put("ok", true);
            default: return new JSONObject().put("ok", false).put("error", "unknown: " + asked.optString("do"));
        }
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {}

    @Override public void onInterrupt() {}

    @Override public void onDestroy() {
        here = null;
        if (link != null) link.close();
        tell();
        super.onDestroy();
    }
}
