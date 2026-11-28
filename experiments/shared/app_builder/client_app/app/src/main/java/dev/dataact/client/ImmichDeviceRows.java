package dev.dataact.client;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

/**
 * The device side of immich_c3 (apps/immich/1.6.0_10-dev-stories): `cli_upload` · device follows immich.cli_uploads,
 * `home_widget` · device follows immich.home_widgets. Each keeps the rows it follows in a file of the app
 * (files/&lt;table&gt;.json, by id), so the phone knows its upload jobs and widgets when it starts again, and shows
 * each row the way the phone can: an ongoing notification for a running upload job (its folder, album and whether it keeps
 * watching) and one for a home-screen photo widget (its album, how often it changes and the photo it shows). A
 * stopped, finished or deleted row takes its notification away. A change is refused only when the row cannot be shown
 * (no id). What the state spec's functions also do — read the folder and upload its files, pick a random photo and
 * write it back as currentAssetId — needs statements, and the device's only channel to the server is the runtime
 * changes it applies and answers (exoapp/server.py: /device/next and /device/answer), so they are not done here.
 */
final class ImmichDeviceRows implements Functions.Body {
    private final String table;
    private final String channel;

    ImmichDeviceRows(String table, String channel) {
        this.table = table;
        this.channel = channel;
    }

    @Override
    public String apply(Context ctx, JSONObject change) throws Exception {
        String op = change.getString("op");
        JSONObject row = op.equals("delete") ? change.getJSONObject("old") : change.getJSONObject("new");
        String id = row.optString("id", "");
        if (id.isEmpty()) {
            return "the " + table + " row has no id";
        }
        JSONObject kept = read(ctx);
        if (op.equals("delete")) {
            kept.remove(id);
            cancel(ctx, id);
        } else {
            kept.put(id, row);
            show(ctx, id, row);
        }
        write(ctx, kept);
        return null;
    }

    @Override
    public void undo(Context ctx, JSONObject change) throws Exception {
        String op = change.getString("op");
        JSONObject kept = read(ctx);
        if (op.equals("insert")) {
            String id = change.getJSONObject("new").getString("id");
            kept.remove(id);
            cancel(ctx, id);
        } else {
            JSONObject old = change.getJSONObject("old");
            kept.put(old.getString("id"), old);
            show(ctx, old.getString("id"), old);
        }
        write(ctx, kept);
    }

    private void show(Context ctx, String id, JSONObject row) {
        String title;
        String text;
        boolean shown;
        if (table.equals("immich.cli_uploads")) {
            String status = row.optString("status", "running");
            shown = status.equals("running");
            title = "Uploading " + row.optString("folderPath", "a folder");
            text = (row.optBoolean("watch", false) ? "watching for new files" : "one pass")
                    + (row.isNull("albumName") ? "" : ", into " + row.optString("albumName"))
                    + (row.optBoolean("deleteAfterUpload", false) ? ", deleting uploaded files" : "");
        } else {
            shown = true;
            title = "Photo widget";
            text = (row.isNull("albumId") ? "from the timeline" : "from album " + row.optString("albumId"))
                    + ", changes every " + row.optInt("refreshMinutes", 15) + " min"
                    + (row.isNull("currentAssetId") ? "" : ", showing " + row.optString("currentAssetId"));
        }
        if (!shown) {
            cancel(ctx, id);
            return;
        }
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(channel, title, NotificationManager.IMPORTANCE_LOW));
        Notification n = new Notification.Builder(ctx, channel)
                .setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentTitle(title)
                .setContentText(text)
                .setOngoing(true)
                .build();
        nm.notify(table + ":" + id, 1, n);
    }

    private void cancel(Context ctx, String id) {
        ctx.getSystemService(NotificationManager.class).cancel(table + ":" + id, 1);
    }

    private File file(Context ctx) {
        return new File(ctx.getFilesDir(), table + ".json");
    }

    private JSONObject read(Context ctx) throws Exception {
        File f = file(ctx);
        if (!f.exists()) {
            return new JSONObject();
        }
        byte[] data = new byte[(int) f.length()];
        try (InputStream in = new FileInputStream(f)) {
            int off = 0;
            while (off < data.length) {
                int n = in.read(data, off, data.length - off);
                if (n < 0) {
                    break;
                }
                off += n;
            }
        }
        return new JSONObject(new String(data, StandardCharsets.UTF_8));
    }

    private void write(Context ctx, JSONObject kept) throws Exception {
        File tmp = new File(ctx.getFilesDir(), table + ".json.tmp");
        try (OutputStream out = new FileOutputStream(tmp)) {
            out.write(kept.toString().getBytes(StandardCharsets.UTF_8));
        }
        if (!tmp.renameTo(file(ctx))) {
            throw new Exception("could not keep " + table);
        }
    }
}
