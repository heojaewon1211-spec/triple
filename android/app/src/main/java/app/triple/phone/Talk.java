package app.triple.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Environment;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.Base64;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** What the user asks of the PC from here, what it says to that, and the files that go both ways. */
final class Talk {
    static volatile Runnable watching; // the window of the talk

    private static final String CHANNEL = "answers", QUESTIONS = "questions", FOLDER = "Triple";
    private static final int MOST_SAID = 60, MOST_PIECE = 768 * 1024;
    private static final long MOST_BYTES = 2L << 30, STAYS = 10 * 60_000;

    record Said(String who, String text) {} // "me", "pc" or "problem"

    record Kept(String id, String name, File file) {}

    private record Item(long id, String pc, JSONObject what, List<Kept> files, long at) {}

    private static final class Coming {
        Uri uri;
        OutputStream out;
        long size;
        String name;
    }

    private final Context context;
    private final File folder;
    private final List<Said> said = new ArrayList<>();
    private final List<Item> line = new ArrayList<>();
    private final Map<String, Long> waited = new HashMap<>(); // when each PC was last here to be asked
    private final Map<String, Coming> coming = new HashMap<>();
    private boolean over;
    boolean working, fresh;
    String step = "";
    private String asked = ""; // the PC that was asked last
    private final Map<String, Long> heard = new HashMap<>(); // the last thing each PC said
    private long lastId;

    Talk(Context context) {
        this.context = context;
        folder = new File(context.getCacheDir(), "going");
        File[] old = folder.listFiles();
        if (old != null) for (File f : old) f.delete();
        context.getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(CHANNEL, "PC의 대답", NotificationManager.IMPORTANCE_DEFAULT));
        context.getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(QUESTIONS, "PC가 물어보는 것", NotificationManager.IMPORTANCE_HIGH));
    }

    private static void changed() {
        Runnable w = watching;
        if (w != null) w.run();
    }

    // asking -----------------------------------------------------------------------------------------------
    /** Is that PC's Triple there to be asked? */
    synchronized boolean hears(String pc) {
        Long at = waited.get(pc);
        return at != null && SystemClock.elapsedRealtime() - at < 45_000;
    }

    /** A copy of what another app shared: its permission may end with the window. */
    Kept keep(Uri uri) throws IOException {
        if (!ContentResolver.SCHEME_CONTENT.equals(uri.getScheme()) || String.valueOf(uri.getAuthority()).startsWith(context.getPackageName()))
            throw new IOException("보낼 수 없는 파일이에요.");
        String name = "file";
        try (Cursor c = context.getContentResolver().query(uri, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && c.getString(0) != null) name = c.getString(0);
        } catch (RuntimeException ignored) { // it goes without its name
        }
        folder.mkdirs();
        Kept kept;
        synchronized (this) {
            lastId = Math.max(lastId + 1, System.currentTimeMillis());
            kept = new Kept("f" + lastId, name, new File(folder, "f" + lastId));
        }
        try (InputStream in = context.getContentResolver().openInputStream(uri); OutputStream out = new FileOutputStream(kept.file())) {
            if (in == null) throw new IOException("열 수 없는 파일이에요.");
            byte[] piece = new byte[1 << 16];
            long all = 0;
            for (int n; (n = in.read(piece)) > 0; ) {
                if ((all += n) > MOST_BYTES) throw new IOException("파일이 너무 커요 (2GB까지).");
                out.write(piece, 0, n);
            }
        } catch (IOException | RuntimeException e) {
            kept.file().delete();
            throw e instanceof IOException io ? io : new IOException("열 수 없는 파일이에요.");
        }
        return kept;
    }

    synchronized void ask(String pc, String text, List<Kept> files) throws JSONException {
        StringBuilder shown = new StringBuilder(text);
        for (Kept f : files) shown.append(shown.length() > 0 ? "\n" : "").append("📎 ").append(f.name());
        say("me", shown.toString());
        JSONArray rows = new JSONArray();
        for (Kept f : files) rows.put(new JSONObject().put("id", f.id()).put("name", f.name()).put("size", f.file().length()));
        add(pc, new JSONObject().put("text", text).put("fresh", fresh).put("files", rows), files);
        fresh = false;
        asked = pc;
        working = true;
        step = files.isEmpty() ? "" : "파일을 보내고 있어요";
        changed();
    }

    synchronized void stop(String pc) throws JSONException {
        line.removeIf(it -> { // what it has not taken yet is not asked any more
            if (!it.pc().equals(pc)) return false;
            for (Kept f : it.files()) f.file().delete();
            return true;
        });
        add(pc, new JSONObject().put("stop", true), List.of());
        step = "멈추는 중";
        if (!hears(pc)) {
            working = false;
            step = "";
            say("problem", "PC에 지금 닿지 않아요. 곧 다시 이어지면 멈추라고 할게요.");
        }
        changed();
    }

    private void add(String pc, JSONObject what, List<Kept> files) throws JSONException {
        lastId = Math.max(lastId + 1, System.currentTimeMillis()); // grows over restarts as well: the PC takes none twice
        line.add(new Item(lastId, pc, what.put("id", lastId), files, SystemClock.elapsedRealtime()));
        notifyAll();
    }

    synchronized void newTalk() {
        fresh = true;
        said.clear();
        working = false;
        step = "";
        changed();
    }

    synchronized List<Said> all() {
        return new ArrayList<>(said);
    }

    private void say(String who, String text) {
        said.add(new Said(who, text));
        if (said.size() > MOST_SAID) said.remove(0);
    }

    // the PC -----------------------------------------------------------------------------------------------
    /** The PC waits here for the next thing; `done` is the one it has taken. */
    synchronized JSONObject waitFor(String pc, long done, int seconds, boolean first) throws JSONException, InterruptedException {
        boolean was = hears(pc);
        long end = SystemClock.elapsedRealtime() + Math.max(1, Math.min(60, seconds)) * 1000L;
        waited.put(pc, end);
        if (!was) changed();
        for (Iterator<Item> i = line.iterator(); i.hasNext(); ) {
            Item it = i.next();
            boolean late = SystemClock.elapsedRealtime() - it.at() > STAYS; // asked long ago: nobody expects it now
            if (it.id() != done && !late) continue;
            i.remove();
            for (Kept f : it.files()) f.file().delete();
            if (late && it.id() != done && !it.what().has("stop")) {
                working = false;
                say("problem", "PC가 받지 못해서 하지 않았어요.");
                changed();
            }
        }
        if (first && working && pc.equals(asked) && line.stream().noneMatch(it -> it.pc().equals(pc))) { // it was started anew
            working = false;
            step = "";
            say("problem", "PC의 Triple이 다시 켜졌어요. 하던 일이 끝났는지 PC에서 봐 주세요.");
            changed();
        }
        JSONObject out = new JSONObject().put("ok", true);
        for (long now; !over && (now = SystemClock.elapsedRealtime()) < end; ) {
            for (Item it : line) if (it.pc().equals(pc)) return out.put("item", it.what());
            wait(end - now);
        }
        waited.put(pc, SystemClock.elapsedRealtime());
        return out;
    }

    /** A piece of a file that goes to the PC. Only what the user has just sent can be had. */
    JSONObject piece(JSONObject asked) throws JSONException, IOException {
        File file = null;
        synchronized (this) {
            waited.put(asked.getString("pc"), SystemClock.elapsedRealtime());
            for (Item it : line) if (it.pc().equals(asked.getString("pc"))) for (Kept f : it.files()) if (f.id().equals(asked.optString("file"))) file = f.file();
        }
        if (file == null) throw new IOException("no such file");
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            long at = Math.max(0, asked.optLong("at"));
            byte[] piece = new byte[(int) Math.max(0, Math.min(Math.min(MOST_PIECE, Math.max(1, asked.optInt("most", MOST_PIECE))), in.length() - at))];
            in.seek(at);
            in.readFully(piece);
            return new JSONObject().put("ok", true).put("data", Base64.encodeToString(piece, Base64.NO_WRAP)).put("end", at + piece.length >= in.length());
        }
    }

    synchronized JSONObject told(JSONObject what) throws JSONException {
        long nr = what.optLong("nr");
        if (nr != 0 && Long.valueOf(nr).equals(heard.put(what.optString("pc"), nr))) return new JSONObject().put("ok", true); // said again
        String state = what.optString("state"), text = what.optString("text"), problem = what.optString("problem");
        if (state.equals("working")) {
            working = true;
            step = what.optBoolean("practice") ? "연습 모드예요. PC에서 실제로 누르지는 않아요" : "";
        }
        if (what.has("step")) step = what.optString("step");
        if (!text.isBlank()) say("pc", text);
        if (!problem.isBlank()) say("problem", problem);
        if (state.equals("done")) {
            if (!what.optBoolean("news")) { // something else that is going on there goes on
                working = false;
                step = "";
            }
            if (watching == null) announce(problem.isBlank() ? text.isBlank() ? "다 했어요." : text : problem);
        }
        changed();
        return new JSONObject().put("ok", true);
    }

    /** The phone is locked: a question of the PC, as a notification. `false`: notifications are not allowed. */
    boolean asks(String title, String body) {
        if (!context.getSystemService(NotificationManager.class).areNotificationsEnabled()) return false;
        notify(2, QUESTIONS, "PC에서 물어봐요", body.isBlank() ? title : title + "\n" + body);
        return true;
    }

    void asksNoMore() {
        context.getSystemService(NotificationManager.class).cancel(2);
    }

    private void announce(String text) {
        notify(1, CHANNEL, "PC의 Triple", text);
    }

    private void notify(int id, String channel, String title, String text) {
        try {
            context.getSystemService(NotificationManager.class).notify(id, new Notification.Builder(context, channel).setSmallIcon(R.drawable.note)
                .setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setContentIntent(PendingIntent.getActivity(context, 0, new Intent(context, AskActivity.class), PendingIntent.FLAG_IMMUTABLE)).build());
        } catch (SecurityException ignored) { // not allowed: it stands in the window
        }
    }

    // files from the PC -------------------------------------------------------------------------------------
    JSONObject put(JSONObject asked) throws JSONException, IOException {
        String key = asked.getString("pc") + ":" + asked.getString("file");
        synchronized (coming) {
            long at = asked.optLong("at");
            Coming c = coming.get(key);
            try {
                if (at == 0) {
                    if (c != null) drop(key);
                    if (coming.size() >= 4) for (String old : new ArrayList<>(coming.keySet())) drop(old); // broken off
                    coming.put(key, c = begin(asked.optString("name"), asked.optString("kind")));
                }
                if (c == null || c.size != at) throw new IOException("out of step");
                byte[] data = Base64.decode(asked.optString("data"), Base64.DEFAULT);
                if ((c.size += data.length) > MOST_BYTES) throw new IOException("파일이 너무 커요 (2GB까지).");
                c.out.write(data);
                if (!asked.optBoolean("end")) return new JSONObject().put("ok", true);
                c.out.close();
                ContentValues ready = new ContentValues();
                ready.put(MediaStore.MediaColumns.IS_PENDING, 0);
                context.getContentResolver().update(c.uri, ready, null, null);
                coming.remove(key);
                return new JSONObject().put("ok", true).put("saved", c.name);
            } catch (IOException | RuntimeException e) {
                drop(key);
                throw e;
            }
        }
    }

    private Coming begin(String name, String kind) throws IOException {
        name = name.replaceAll("[/\\\\\\p{Cntrl}]", "_").replaceAll("^\\.+", "");
        if (name.isBlank()) name = "file";
        boolean image = kind.startsWith("image/"), video = kind.startsWith("video/");
        String in = image ? Environment.DIRECTORY_PICTURES : video ? Environment.DIRECTORY_MOVIES : Environment.DIRECTORY_DOWNLOADS;
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        v.put(MediaStore.MediaColumns.MIME_TYPE, kind.isBlank() ? "application/octet-stream" : kind);
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, in + "/" + FOLDER);
        v.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Coming c = new Coming();
        String where = MediaStore.VOLUME_EXTERNAL_PRIMARY;
        c.uri = context.getContentResolver().insert(image ? MediaStore.Images.Media.getContentUri(where) : video ? MediaStore.Video.Media.getContentUri(where)
            : MediaStore.Downloads.getContentUri(where), v);
        if (c.uri == null) throw new IOException("저장할 수 없어요.");
        c.name = in + "/" + FOLDER + "/" + name;
        c.out = context.getContentResolver().openOutputStream(c.uri);
        if (c.out == null) {
            context.getContentResolver().delete(c.uri, null, null);
            throw new IOException("저장할 수 없어요.");
        }
        return c;
    }

    private void drop(String key) {
        Coming c = coming.remove(key);
        if (c == null) return;
        try {
            c.out.close();
        } catch (IOException ignored) { // it goes anyway
        }
        context.getContentResolver().delete(c.uri, null, null);
    }

    synchronized void close() {
        over = true;
        notifyAll();
    }
}
