package app.triple.phone;

import android.content.Context;
import android.content.SharedPreferences;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.json.JSONException;
import org.json.JSONObject;

/** The PCs that may use this phone. Only the hash of what each shows is kept. */
final class Pcs {
    record Pc(String id, String name) {}

    private final SharedPreferences kept;

    Pcs(Context context) {
        kept = context.getSharedPreferences("pcs", Context.MODE_PRIVATE);
    }

    synchronized String phoneId() {
        String id = kept.getString("id", null);
        if (id == null) {
            id = UUID.randomUUID().toString();
            kept.edit().putString("id", id).commit();
        }
        return id;
    }

    synchronized List<Pc> all() {
        List<Pc> out = new ArrayList<>();
        for (String k : kept.getAll().keySet()) {
            if (!k.startsWith("pc:")) continue;
            try {
                out.add(new Pc(k.substring(3), new JSONObject(kept.getString(k, "{}")).optString("name", "PC")));
            } catch (JSONException ignored) { // a broken row is no PC
            }
        }
        return out;
    }

    /** Returns the token: said once, to that PC. */
    synchronized String add(String name) throws GeneralSecurityException, JSONException {
        String token = Secret.newToken();
        String shown = name.replaceAll("\\p{Cntrl}", " ").trim();
        JSONObject row = new JSONObject().put("name", shown.isEmpty() ? "PC" : shown.substring(0, Math.min(40, shown.length())))
            .put("hash", Secret.hex(Secret.sha256(token.getBytes())));
        kept.edit().putString("pc:" + UUID.randomUUID(), row.toString()).commit();
        return token;
    }

    /** The PC with this token, or null. */
    synchronized Pc known(String token) throws GeneralSecurityException {
        String hash = Secret.hex(Secret.sha256(token.getBytes()));
        for (Pc pc : all()) {
            try {
                if (Secret.same(new JSONObject(kept.getString("pc:" + pc.id(), "{}")).optString("hash"), hash)) return pc;
            } catch (JSONException ignored) { // a broken row is no PC
            }
        }
        return null;
    }

    synchronized void forget(String id) {
        kept.edit().remove("pc:" + id).commit();
    }
}
