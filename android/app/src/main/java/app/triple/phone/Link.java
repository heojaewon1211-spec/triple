package app.triple.phone;

import android.content.Context;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.SystemClock;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Log;
import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.spec.ECGenParameterSpec;
import java.util.Collections;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLServerSocket;
import javax.net.ssl.SSLSocket;
import javax.security.auth.x500.X500Principal;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * What a PC talks to: TLS with a key made on this phone, one JSON object a line each way. A PC first shows that it knows the
 * code on the screen and gets a token; with the token it comes back. Without one of them nothing is answered.
 */
final class Link {
    static final int PORT = 47654, ASK_PORT = 47653;
    private static final String TAG = "Triple", KEY = "triple-link";
    private static final int LONGEST_LINE = 1 << 20, MOST_STRANGERS = 6, MOST_AT_ONCE = 16, MOST_WRONG = 5, IDLE_MS = 180_000;
    static final long CODE_LASTS_MS = 180_000;

    interface Answers { JSONObject answer(JSONObject asked) throws Exception; }

    private final Context context;
    private final Answers answers;
    private final Runnable changed;
    final Pcs pcs;
    /** A connection: of which PC ("" before it is known), and since when nothing was asked on it. */
    private static final class Line {
        volatile String id = "";
        volatile long idle = SystemClock.elapsedRealtime(); // 0: it is being answered
    }

    private final Map<Socket, Line> open = new ConcurrentHashMap<>();
    private volatile boolean over;
    private ServerSocket server;
    private DatagramSocket asked;
    private byte[] certificate;
    private String code;
    private long codeUntil;
    private int wrong;
    private WifiManager.MulticastLock hears;

    Link(Context context, Answers answers, Runnable changed) {
        this.context = context;
        this.answers = answers;
        this.changed = changed;
        pcs = new Pcs(context);
    }

    void start() {
        new Thread(this::serve, "triple-link").start();
        new Thread(this::beFound, "triple-found").start();
    }

    void close() {
        over = true;
        noCode();
        shut(server);
        shut(asked);
        for (Socket s : open.keySet()) shut(s);
    }

    private static void shut(AutoCloseable c) {
        try {
            if (c != null) c.close();
        } catch (Exception ignored) { // it is over anyway
        }
    }

    // the code ---------------------------------------------------------------------------------------------
    synchronized String showCode() {
        code = Secret.newCode();
        codeUntil = SystemClock.elapsedRealtime() + CODE_LASTS_MS;
        wrong = 0;
        if (BuildConfig.DEBUG) Log.i(TAG, "code " + code); // for scripts/phone_check.py, never in a release
        try {
            hears = context.getSystemService(WifiManager.class).createMulticastLock("triple");
            hears.setReferenceCounted(false);
            hears.acquire();
        } catch (RuntimeException e) { // no Wi-Fi: the address is typed in then
            hears = null;
        }
        return code;
    }

    synchronized void noCode() {
        code = null;
        if (hears != null && hears.isHeld()) hears.release();
        hears = null;
    }

    synchronized String code() {
        if (code != null && SystemClock.elapsedRealtime() > codeUntil) noCode();
        return code;
    }

    private synchronized boolean isRight(byte[] key, String proof, String nonce) throws GeneralSecurityException {
        if (code() == null) return false;
        if (Secret.same(Secret.proof(key, "pc", nonce), proof)) {
            noCode(); // one code, one PC
            return true;
        }
        if (++wrong >= MOST_WRONG) noCode();
        return false;
    }

    boolean connected() {
        return open.values().stream().anyMatch(l -> !l.id.isEmpty());
    }

    void forget(String id) {
        pcs.forget(id);
        open.forEach((socket, of) -> { if (of.id.equals(id)) shut(socket); });
        changed.run();
    }

    /** A PC that slept or left the network does not say so: the connection that rests longest makes room for the new one. */
    private void makeRoom(Socket fresh) {
        while (open.values().stream().filter(l -> !l.id.isEmpty()).count() > MOST_AT_ONCE) {
            Socket oldest = null;
            long since = Long.MAX_VALUE;
            for (Map.Entry<Socket, Line> e : open.entrySet()) {
                Line l = e.getValue();
                if (e.getKey() == fresh || l.id.isEmpty() || l.idle == 0 || l.idle >= since) continue;
                oldest = e.getKey();
                since = l.idle;
            }
            if (oldest == null) return;
            open.remove(oldest);
            shut(oldest);
        }
    }

    /** The addresses of this phone in the home network. */
    static String address() {
        try {
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces()))
                if (n.isUp() && !n.isLoopback() && n.getName().matches("(wlan|eth|ap|swlan).*"))
                    for (InetAddress a : Collections.list(n.getInetAddresses()))
                        if (a instanceof Inet4Address && a.isSiteLocalAddress()) return a.getHostAddress();
        } catch (IOException ignored) { // no network
        }
        return "";
    }

    // the server -------------------------------------------------------------------------------------------
    private SSLContext ownKey() throws GeneralSecurityException, IOException {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (!store.containsAlias(KEY)) {
            KeyPairGenerator make = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
            make.initialize(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
                .setCertificateSubject(new X500Principal("CN=Triple phone"))
                .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
                .build());
            make.generateKeyPair();
        }
        certificate = store.getCertificate(KEY).getEncoded();
        KeyManagerFactory keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        keys.init(store, null);
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(keys.getKeyManagers(), null, null);
        return tls;
    }

    private void serve() {
        while (!over) {
            try {
                SSLServerSocket s = (SSLServerSocket) ownKey().getServerSocketFactory().createServerSocket(PORT, 8);
                s.setEnabledProtocols(new String[] {"TLSv1.2", "TLSv1.3"});
                server = s;
                if (over) shut(s);
                while (!over) {
                    SSLSocket pc = (SSLSocket) s.accept();
                    if (open.values().stream().filter(l -> l.id.isEmpty()).count() >= MOST_STRANGERS) {
                        shut(pc);
                        continue;
                    }
                    open.put(pc, new Line());
                    new Thread(() -> talk(pc), "triple-pc").start();
                }
            } catch (Exception e) {
                if (over) return;
                Log.w(TAG, "link", e);
                shut(server);
                SystemClock.sleep(3000);
            }
        }
    }

    private void talk(SSLSocket pc) {
        try (pc) {
            pc.setSoTimeout(10_000); // who it is must be said at once
            pc.setTcpNoDelay(true);
            InputStream in = new BufferedInputStream(pc.getInputStream());
            OutputStream out = pc.getOutputStream();
            JSONObject first = new JSONObject(line(in, 4096));
            Pcs.Pc who;
            if ("pair".equals(first.optString("do"))) {
                String nonce = first.optString("nonce"), shown = code();
                byte[] key = shown == null ? null : Secret.key(shown, certificate);
                if (key == null || nonce.length() < 16 || !isRight(key, first.optString("proof"), nonce)) {
                    say(out, new JSONObject().put("ok", false).put("error", shown == null ? "no code" : "wrong code"));
                    return;
                }
                String token = pcs.add(first.optString("name"));
                who = pcs.known(token);
                say(out, about().put("ok", true).put("proof", Secret.proof(key, "phone", nonce)).put("token", token));
            } else {
                who = "hello".equals(first.optString("do")) ? pcs.known(first.optString("token")) : null;
                if (who == null) {
                    say(out, new JSONObject().put("ok", false).put("error", "not connected"));
                    return;
                }
                say(out, about().put("ok", true));
            }
            Line own = open.get(pc);
            if (own == null) return;
            own.id = who.id();
            makeRoom(pc);
            changed.run();
            pc.setSoTimeout(IDLE_MS); // a PC that comes back makes a new one
            pc.setKeepAlive(true);
            while (!over) {
                String said = line(in, LONGEST_LINE);
                if (said == null) return;
                own.idle = 0;
                JSONObject ask = new JSONObject(said), reply;
                if ("forget me".equals(ask.optString("do"))) { // the PC ends it: its token is worth nothing from now on
                    say(out, new JSONObject().put("ok", true).put("id", ask.opt("id")));
                    forget(who.id()); // and its other connections with it
                    return;
                }
                try {
                    reply = answers.answer(ask.put("pc", who.id())); // never what the PC says it is
                } catch (Exception e) {
                    reply = new JSONObject().put("ok", false).put("error", String.valueOf(e.getMessage()));
                }
                say(out, reply.put("id", ask.opt("id")));
                own.idle = SystemClock.elapsedRealtime();
            }
        } catch (IOException | JSONException | GeneralSecurityException | NullPointerException e) {
            Log.i(TAG, "a PC is gone: " + e.getClass().getSimpleName());
        } finally {
            open.remove(pc);
            changed.run();
        }
    }

    JSONObject about() throws JSONException {
        return new JSONObject().put("phone", pcs.phoneId()).put("name", Build.MODEL).put("version", BuildConfig.VERSION_NAME)
            .put("android", Build.VERSION.SDK_INT);
    }

    private static void say(OutputStream out, JSONObject what) throws IOException {
        synchronized (out) {
            out.write((what + "\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
        }
    }

    private static String line(InputStream in, int most) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        for (int c = in.read(); c != '\n'; c = in.read()) {
            if (c < 0) return null;
            if (b.size() >= most) throw new IOException("too long");
            b.write(c);
        }
        return b.toString(StandardCharsets.UTF_8.name());
    }

    // being found ------------------------------------------------------------------------------------------
    private void beFound() {
        while (!over) {
            try (DatagramSocket s = new DatagramSocket(ASK_PORT)) {
                asked = s;
                byte[] room = new byte[64];
                while (!over) {
                    DatagramPacket p = new DatagramPacket(room, room.length);
                    s.receive(p);
                    if (!new String(p.getData(), 0, p.getLength(), StandardCharsets.US_ASCII).startsWith("TRIPLE?")) continue;
                    JSONObject me = new JSONObject().put("triple", 1).put("phone", pcs.phoneId()).put("port", PORT);
                    if (code() != null) me.put("name", Build.MODEL); // its name only while the user connects a PC
                    byte[] said = me.toString().getBytes(StandardCharsets.UTF_8);
                    s.send(new DatagramPacket(said, said.length, p.getSocketAddress()));
                }
            } catch (IOException | JSONException e) {
                if (!over) SystemClock.sleep(3000);
            }
        }
    }
}
