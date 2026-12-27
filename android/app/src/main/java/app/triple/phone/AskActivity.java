package app.triple.phone;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONException;

/** The talk with the PC: ask it for something, send it files. Other apps share into it; nothing goes before 보내기 is pressed. */
public class AskActivity extends Activity {
    private static final int PICK = 1, MOST_FILES = 30;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<Talk.Kept> files = new ArrayList<>();
    private List<Talk.Said> painted;
    private LinearLayout talk;
    private ScrollView scroll;
    private EditText words;
    private Button send, stop;
    private TextView who, how, with;
    private String pc = "";
    private int reading; // files that are still being copied

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(16), dp(12), dp(16), dp(12));

        LinearLayout head = row(page);
        who = text(head, "", 17, R.color.ink);
        who.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        who.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        button(head, "새 대화", R.color.card, R.color.ink, () -> { if (Hands.here != null) Hands.here.talk.newTalk(); });

        scroll = new ScrollView(this);
        talk = new LinearLayout(this);
        talk.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(talk);
        page.addView(scroll, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));

        LinearLayout now = row(page);
        how = text(now, "", 14, R.color.muted);
        how.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        stop = button(now, "■ 멈춤", R.color.stop, R.color.on_stop, () -> safely(() -> Hands.here.talk.stop(pc)));
        with = text(page, "", 14, R.color.live);
        with.setOnClickListener(v -> { drop(); paint(); });

        words = new EditText(this);
        words.setHint("PC에 시킬 일을 적거나 말해 주세요");
        words.setMaxLines(5);
        words.setTextSize(16);
        words.setTextColor(getColor(R.color.ink));
        words.setHintTextColor(getColor(R.color.muted));
        words.setBackground(round(R.color.card));
        words.setPadding(dp(14), dp(12), dp(14), dp(12));
        page.addView(words);
        LinearLayout below = row(page);
        button(below, "사진·파일", R.color.card, R.color.ink, () -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), PICK));
        send = button(below, "보내기", R.color.live, R.color.on_live, this::send);
        LinearLayout.LayoutParams rest = new LinearLayout.LayoutParams(0, dp(50), 1);
        rest.setMarginStart(dp(8));
        send.setLayoutParams(rest);
        send.addOnLayoutChangeListener((v, a, b, c, d, e, f, g, h) -> v.post(() -> Shown.tell("send", v)));
        LinearLayout whole = new LinearLayout(this); // it takes the place of the bars and the keyboard; the page keeps its own margins
        whole.setFitsSystemWindows(true);
        whole.addView(page, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.MATCH_PARENT));
        setContentView(whole);
        if (state == null) shared(getIntent());
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        shared(intent);
    }

    @Override protected void onResume() {
        super.onResume();
        if (Hands.here == null || Hands.here.link.pcs.all().isEmpty()) { // to be turned on or connected first
            startActivity(new Intent(this, MainActivity.class));
            finish();
            return;
        }
        Talk.watching = () -> main.post(this::paint);
        paint();
    }

    @Override protected void onPause() {
        Talk.watching = null;
        main.removeCallbacksAndMessages(null);
        super.onPause();
    }

    @Override protected void onDestroy() {
        if (isFinishing()) drop();
        super.onDestroy();
    }

    // files ------------------------------------------------------------------------------------------------
    private void shared(Intent intent) {
        String action = String.valueOf(intent.getAction());
        if (!action.equals(Intent.ACTION_SEND) && !action.equals(Intent.ACTION_SEND_MULTIPLE)) return;
        CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if (text != null && words.getText().length() == 0) words.setText(text.length() > 20_000 ? text.subSequence(0, 20_000) : text);
        List<Uri> uris = new ArrayList<>();
        if (action.equals(Intent.ACTION_SEND)) {
            Uri one = intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri.class);
            if (one != null) uris.add(one);
        } else {
            ArrayList<Uri> all = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri.class);
            if (all != null) uris.addAll(all);
        }
        take(uris);
        setIntent(new Intent());
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK || result != RESULT_OK || data == null) return;
        List<Uri> uris = new ArrayList<>();
        ClipData many = data.getClipData();
        if (many != null) for (int i = 0; i < many.getItemCount(); i++) uris.add(many.getItemAt(i).getUri());
        else if (data.getData() != null) uris.add(data.getData());
        take(uris);
    }

    private void take(List<Uri> uris) {
        Hands hands = Hands.here;
        if (hands == null || uris.isEmpty()) return;
        if (files.size() + uris.size() > MOST_FILES) {
            say("한 번에 " + MOST_FILES + "개까지 보낼 수 있어요.");
            return;
        }
        reading++;
        paint();
        new Thread(() -> {
            List<Talk.Kept> got = new ArrayList<>();
            String wrong = "";
            for (Uri u : uris) {
                try {
                    got.add(hands.talk.keep(u));
                } catch (IOException e) {
                    wrong = String.valueOf(e.getMessage());
                }
            }
            String problem = wrong;
            runOnUiThread(() -> {
                reading--;
                files.addAll(got);
                if (!problem.isEmpty()) say(problem);
                paint();
            });
        }, "triple-files").start();
    }

    private void drop() {
        for (Talk.Kept f : files) f.file().delete();
        files.clear();
    }

    // asking -----------------------------------------------------------------------------------------------
    private void send() {
        String text = words.getText().toString().trim();
        if (text.isEmpty() && files.isEmpty()) return;
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 2); // for the answer, when this window is closed
        safely(() -> {
            Hands.here.talk.ask(pc, text, new ArrayList<>(files));
            files.clear(); // they are the talk's now
            words.setText("");
        });
    }

    private interface Doing { void run() throws JSONException; }

    private void safely(Doing what) {
        try {
            if (Hands.here != null) what.run();
        } catch (JSONException e) {
            say("보내지 못했어요.");
        }
        paint();
    }

    private void paint() {
        Hands hands = Hands.here;
        if (hands == null) return;
        List<Pcs.Pc> all = hands.link.pcs.all();
        if (all.isEmpty()) return;
        Pcs.Pc chosen = all.get(0);
        for (Pcs.Pc p : all) if (p.id().equals(pc)) chosen = p;
        if (!hands.talk.hears(chosen.id())) for (Pcs.Pc p : all) if (hands.talk.hears(p.id())) chosen = p; // the one that is on
        pc = chosen.id();
        boolean hears = hands.talk.hears(pc);
        who.setText(chosen.name());
        how.setText(!hears ? "PC의 Triple이 켜져 있지 않아요" : hands.talk.working ? hands.talk.step.isEmpty() ? "하고 있어요" : hands.talk.step : "");
        stop.setVisibility(hands.talk.working ? View.VISIBLE : View.GONE);
        send.setEnabled(hears && reading == 0);
        send.setAlpha(hears && reading == 0 ? 1 : 0.4f);
        with.setVisibility(reading > 0 || !files.isEmpty() ? View.VISIBLE : View.GONE);
        with.setText(reading > 0 ? "파일을 준비하고 있어요" : files.size() == 1 ? "📎 " + files.get(0).name() + "  (눌러서 빼기)" : "📎 파일 " + files.size() + "개  (눌러서 빼기)");
        List<Talk.Said> said = hands.talk.all();
        if (!said.equals(painted)) paint(said); // else a marked text stays marked
        main.removeCallbacksAndMessages(null);
        main.postDelayed(this::paint, 5000); // whether the PC is still there
    }

    private void paint(List<Talk.Said> said) {
        painted = said;
        talk.removeAllViews();
        for (Talk.Said s : said) {
            TextView t = text(talk, s.text(), 16, s.who().equals("problem") ? R.color.stop : s.who().equals("me") ? R.color.on_live : R.color.ink);
            t.setTextIsSelectable(true);
            t.setPadding(dp(14), dp(10), dp(14), dp(10));
            t.setBackground(round(s.who().equals("me") ? R.color.live : R.color.card));
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            p.gravity = s.who().equals("me") ? Gravity.END : Gravity.START;
            p.setMargins(s.who().equals("me") ? dp(40) : 0, dp(8), s.who().equals("me") ? 0 : dp(24), 0);
            t.setLayoutParams(p);
        }
        scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
    }

    // parts ------------------------------------------------------------------------------------------------
    private void say(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    private int dp(int n) {
        return Math.round(n * getResources().getDisplayMetrics().density);
    }

    private LinearLayout row(LinearLayout in) {
        LinearLayout r = new LinearLayout(this);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setPadding(0, dp(6), 0, dp(6));
        in.addView(r);
        return r;
    }

    private TextView text(LinearLayout in, String said, int size, int color) {
        TextView t = new TextView(this);
        t.setText(said);
        t.setTextSize(size);
        t.setTextColor(getColor(color));
        in.addView(t);
        return t;
    }

    private Button button(LinearLayout in, String said, int back, int ink, Runnable then) {
        Button b = new Button(this);
        b.setText(said);
        b.setAllCaps(false);
        b.setTextSize(15);
        b.setTextColor(getColor(ink));
        b.setBackground(round(back));
        b.setPadding(dp(16), 0, dp(16), 0);
        b.setStateListAnimator(null);
        b.setOnClickListener(v -> then.run());
        in.addView(b, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(50)));
        return b;
    }

    private GradientDrawable round(int color) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(getColor(color));
        g.setCornerRadius(dp(14));
        return g;
    }
}
