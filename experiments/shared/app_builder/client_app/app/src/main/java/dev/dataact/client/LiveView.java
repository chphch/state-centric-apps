package dev.dataact.client;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;

import org.json.JSONObject;

/**
 * `live_updates` · device: follows listenbrainz.live_subscription (ListenBrainz c3,
 * ../../../../../../../../apps/listenbrainz/c3). An added view opens the user's live view of a listener's listening or
 * of a playlist's edits, and a deleted one closes it; the device writes nothing back to the row. A view is never
 * changed, so an update is refused.
 *
 * What it opens. The deployed app's server has no live channel to subscribe to (it answers statements and the device's
 * runtime changes only), so the view this body opens is the device's standing notification for it, which says what is
 * being watched and stays until the view is deleted; the changes it would hand on are the ones every read of the
 * watched rows already shows.
 */
final class LiveView implements Functions.Body {
    @Override
    public String apply(Context ctx, JSONObject change) throws Exception {
        String op = change.getString("op");
        if (op.equals("delete")) {
            close(ctx, change.getJSONObject("old"));
            return null;
        }
        if (op.equals("update")) {
            return "a live view is never changed";
        }
        open(ctx, change.getJSONObject("new"));
        return null;
    }

    @Override
    public void undo(Context ctx, JSONObject change) throws Exception {
        String op = change.getString("op");
        if (op.equals("insert")) {
            close(ctx, change.getJSONObject("new"));
        } else if (op.equals("delete")) {
            open(ctx, change.getJSONObject("old"));
        }
    }

    private static String watched(JSONObject row) {
        if ("playlist".equals(row.optString("kind"))) {
            return "the edits of playlist " + row.opt("playlist_id");
        }
        return "the listening of user " + row.opt("watched_user_id");
    }

    private static void open(Context ctx, JSONObject row) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("live", "Live views", NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(ctx, "live")
                .setSmallIcon(android.R.drawable.ic_media_play)
                .setContentTitle("Watching live")
                .setContentText(watched(row))
                .setOngoing(true)
                .build();
        nm.notify("live:" + row.opt("id"), 1, n);
    }

    private static void close(Context ctx, JSONObject row) {
        ctx.getSystemService(NotificationManager.class).cancel("live:" + row.opt("id"), 1);
    }
}
