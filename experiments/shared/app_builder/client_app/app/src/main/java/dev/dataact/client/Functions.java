package dev.dataact.client;

import android.content.Context;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * The device side of the minimal code library: one body per `· device` function of the state schema, by the
 * runtime table it follows. A COMMIT's changes are applied all or nothing: when one is refused, those applied before
 * it are undone and the refusal's reason is the answer. A table with no body here is refused, so a COMMIT never
 * passes on a change no code of this app applied.
 */
final class Functions {
    private Functions() {
    }

    interface Body {
        /** Applies one change ({"table", "op", "old", "new"}); null when applied, else why not. */
        String apply(Context ctx, JSONObject change) throws Exception;

        /** Undoes a change apply() applied. */
        void undo(Context ctx, JSONObject change) throws Exception;
    }

    private static final Map<String, Body> BY_TABLE = Map.of(
            "heart.rest", new RestNotification(),
            "listenbrainz.live_subscription", new LiveView(),
            "immich.cli_uploads", new ImmichDeviceRows("immich.cli_uploads", "uploads"),
            "immich.home_widgets", new ImmichDeviceRows("immich.home_widgets", "widgets"));

    static String apply(Context ctx, JSONArray changes) throws Exception {
        List<JSONObject> done = new ArrayList<>();
        for (int i = 0; i < changes.length(); i++) {
            JSONObject change = changes.getJSONObject(i);
            String table = change.getString("table");
            Body body = BY_TABLE.get(table);
            String why = body == null ? "this client app has no code that follows " + table : body.apply(ctx, change);
            if (why != null) {
                undoAll(ctx, done);
                return why;
            }
            done.add(change);
        }
        return null;
    }

    static void undo(Context ctx, JSONArray changes) throws Exception {
        List<JSONObject> all = new ArrayList<>();
        for (int i = 0; i < changes.length(); i++) {
            all.add(changes.getJSONObject(i));
        }
        undoAll(ctx, all);
    }

    private static void undoAll(Context ctx, List<JSONObject> done) throws Exception {
        for (int i = done.size() - 1; i >= 0; i--) {
            JSONObject change = done.get(i);
            BY_TABLE.get(change.getString("table")).undo(ctx, change);
        }
    }
}
