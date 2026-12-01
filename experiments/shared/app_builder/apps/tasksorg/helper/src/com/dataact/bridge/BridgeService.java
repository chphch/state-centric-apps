package com.dataact.bridge;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.ComponentName;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * What another app on the device can do with Tasks.org (experiments/story_success/README.md section 1, condition 1):
 * an HTTP server on the device's localhost (port 8080; adb forward reaches it) with one POST route per way another
 * app opens Tasks.org, each doing exactly what a third-party app holding the permissions the release declares would
 * do with the Android API: ContentResolver.query on the release's content provider, a Tasker/Locale FIRE_SETTING
 * broadcast with a bundle, the Gmail AUTO_SEND activity intent. The body is a JSON object of arguments, the answer a
 * JSON object. It holds no state and reads nothing of the app but through those calls.
 */
public class BridgeService extends Service {
    static final int PORT = 8080;
    static final String TASKS = "org.tasks";
    ServerSocket server;
    volatile boolean running = true;

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            nm.createNotificationChannel(new NotificationChannel("b", "bridge", NotificationManager.IMPORTANCE_MIN));
            startForeground(1, new Notification.Builder(this, "b").setContentTitle("bridge")
                    .setSmallIcon(android.R.drawable.ic_dialog_info).build());
        }
        if (server == null) {
            new Thread(this::serve, "bridge").start();
        }
        return START_STICKY;
    }

    void serve() {
        try {
            server = new ServerSocket(PORT, 50, InetAddress.getByName("127.0.0.1"));
            while (running) {
                final Socket s = server.accept();
                new Thread(() -> handle(s)).start();
            }
        } catch (Exception e) {
            server = null;
        }
    }

    void handle(Socket s) {
        try (Socket sock = s) {
            InputStream in = sock.getInputStream();
            ByteArrayOutputStream head = new ByteArrayOutputStream();
            int b, state = 0;
            while ((b = in.read()) >= 0) {  // read up to the blank line
                head.write(b);
                state = (b == '\r' && (state == 0 || state == 2)) ? state + 1 : (b == '\n' && (state == 1 || state == 3)) ? state + 1 : 0;
                if (state == 4) break;
            }
            String h = head.toString("UTF-8");
            String first = h.split("\r\n")[0];
            int len = 0;
            for (String line : h.split("\r\n")) {
                if (line.toLowerCase().startsWith("content-length:")) len = Integer.parseInt(line.substring(15).trim());
            }
            byte[] body = new byte[len];
            int got = 0;
            while (got < len) {
                int n = in.read(body, got, len - got);
                if (n < 0) break;
                got += n;
            }
            String path = first.split(" ")[1];
            JSONObject args = len > 0 ? new JSONObject(new String(body, 0, got, StandardCharsets.UTF_8)) : new JSONObject();
            int status = 200;
            JSONObject out;
            try {
                out = route(path, args);
            } catch (Throwable t) {
                status = 500;
                out = new JSONObject().put("error", t.getClass().getName() + ": " + t.getMessage());
            }
            byte[] bytes = out.toString().getBytes(StandardCharsets.UTF_8);
            OutputStream os = sock.getOutputStream();
            os.write(("HTTP/1.1 " + status + " X\r\nContent-Type: application/json\r\nContent-Length: " + bytes.length
                    + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            os.write(bytes);
            os.flush();
        } catch (Exception ignored) {
        }
    }

    JSONObject route(String path, JSONObject a) throws Exception {
        switch (path) {
            case "/ping": return new JSONObject().put("ok", true);
            case "/query": return query(a.getString("uri"));
            case "/broadcast": return broadcast(a);
            case "/start_activity": return startActivityIntent(a);
            case "/query_tasks": return query("content://org.tasks.tasksprovider/tasks");
            case "/query_tags": return query("content://org.tasks.tasksprovider/tags");
            case "/tasker_create_task": return taskerCreate(a);
            case "/tasker_list_notification": return taskerList(a);
            case "/voice_add_task": return autoSend(a.optString("text", null));
            case "/fire_setting": return fire(a.getJSONObject("bundle"));
            case "/auto_send": return autoSend(a.optString("text", null));
            default: throw new IllegalArgumentException("no route " + path);
        }
    }

    /** ContentResolver.query(uri, null, null, null, null): every column of the cursor, as the cursor gives it. */
    JSONObject query(String uri) throws Exception {
        ContentResolver cr = getContentResolver();
        Cursor c = cr.query(Uri.parse(uri), null, null, null, null);
        if (c == null) return new JSONObject().put("columns", new JSONArray()).put("rows", new JSONArray()).put("null_cursor", true);
        try {
            JSONArray cols = new JSONArray(), rows = new JSONArray();
            for (String n : c.getColumnNames()) cols.put(n);
            while (c.moveToNext()) {
                JSONArray row = new JSONArray();
                for (int i = 0; i < c.getColumnCount(); i++) {
                    switch (c.getType(i)) {
                        case Cursor.FIELD_TYPE_NULL: row.put(JSONObject.NULL); break;
                        case Cursor.FIELD_TYPE_INTEGER: row.put(c.getLong(i)); break;
                        case Cursor.FIELD_TYPE_FLOAT: row.put(c.getDouble(i)); break;
                        default: row.put(c.getString(i));
                    }
                }
                rows.put(row);
            }
            return new JSONObject().put("columns", cols).put("rows", rows);
        } finally {
            c.close();
        }
    }

    /** The Tasker/Locale plug-in broadcast: an explicit one to the release's FireReceiver, the bundle as given
     *  (an integer value is an int, a string a String). */
    JSONObject fire(JSONObject bundle) throws Exception {
        Bundle b = new Bundle();
        java.util.Iterator<String> it = bundle.keys();
        while (it.hasNext()) {
            String k = it.next();
            Object v = bundle.get(k);
            if (v instanceof Integer) b.putInt(k, (Integer) v);
            else if (v instanceof Long) b.putInt(k, ((Long) v).intValue());
            else b.putString(k, String.valueOf(v));
        }
        Intent i = new Intent("com.twofortyfouram.locale.intent.action.FIRE_SETTING")
                .setComponent(new ComponentName(TASKS, "org.tasks.locale.receiver.FireReceiver"))
                .putExtra("com.twofortyfouram.locale.intent.extra.BUNDLE", b);
        sendBroadcast(i);
        return new JSONObject().put("sent", true);
    }

    /** An Intent from a JSON description: {"action", "component": "pkg/class", "package", "type", "categories": [...],
     *  "extras": {name: string | integer | {"long": n} | {"int": n} | {"bool": b} | double}}. A broadcast to an old app's
     *  manifest receivers names the package (or the component), as a program on the phone must on Android 8 and later. */
    Intent intentOf(JSONObject a) throws Exception {
        Intent i = new Intent();
        if (a.has("action")) i.setAction(a.getString("action"));
        if (a.has("component")) {
            String[] c = a.getString("component").split("/");
            i.setComponent(new ComponentName(c[0], c[1]));
        }
        if (a.has("package")) i.setPackage(a.getString("package"));
        if (a.has("type")) i.setType(a.getString("type"));
        JSONArray cats = a.optJSONArray("categories");
        for (int k = 0; cats != null && k < cats.length(); k++) i.addCategory(cats.getString(k));
        JSONObject ex = a.optJSONObject("extras");
        java.util.Iterator<String> it = ex == null ? new java.util.ArrayList<String>().iterator() : ex.keys();
        while (it.hasNext()) {
            String k = it.next();
            Object v = ex.get(k);
            if (v instanceof JSONObject) {
                JSONObject o = (JSONObject) v;
                if (o.has("long")) i.putExtra(k, o.getLong("long"));
                else if (o.has("int")) i.putExtra(k, o.getInt("int"));
                else if (o.has("bool")) i.putExtra(k, o.getBoolean("bool"));
            } else if (v instanceof Integer) i.putExtra(k, (Integer) v);
            else if (v instanceof Long) i.putExtra(k, (Long) v);
            else if (v instanceof Double) i.putExtra(k, (Double) v);
            else if (v instanceof Boolean) i.putExtra(k, (Boolean) v);
            else i.putExtra(k, String.valueOf(v));
        }
        return i;
    }

    /** The app is installed and its process may be down (the environment stops it to replace its files), which Android
     *  counts as the app's stopped state: a broadcast naming only a package skips a stopped app unless it says so. */
    JSONObject broadcast(JSONObject a) throws Exception {
        sendBroadcast(intentOf(a).addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES));
        return new JSONObject().put("sent", true);
    }

    JSONObject startActivityIntent(JSONObject a) throws Exception {
        Intent i = intentOf(a).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(i);
        return new JSONObject().put("sent", true);
    }

    /** Tasker's "create task" bundle, the keys the release reads (TaskerTaskCreator), the version marker any value but -1. */
    JSONObject taskerCreate(JSONObject a) throws Exception {
        JSONObject b = new JSONObject().put("org.tasks.locale.create.INT_VERSION_CODE", 713);
        String[][] keys = {{"title", "STRING_TITLE"}, {"due_date", "STRING_DUE_DATE"}, {"due_time", "STRING_DUE_TIME"},
                {"priority", "STRING_PRIORITY"}, {"description", "STRING_DESCRIPTION"}};
        for (String[] k : keys) {
            if (a.has(k[0]) && !a.isNull(k[0])) b.put("org.tasks.locale.create." + k[1], String.valueOf(a.get(k[0])));
        }
        return fire(b);
    }

    /** Tasker's "list notification" bundle: the list selector string. */
    JSONObject taskerList(JSONObject a) throws Exception {
        JSONObject b = new JSONObject().put("org.tasks.locale.INT_VERSION_CODE", 713)
                .put("org.tasks.locale.STRING_FILTER", a.getString("filter"));
        return fire(b);
    }

    /** The Gmail voice-command intent: com.google.android.gm.action.AUTO_SEND with the text as EXTRA_TEXT. */
    JSONObject autoSend(String text) throws Exception {
        Intent i = new Intent("com.google.android.gm.action.AUTO_SEND").setType("text/plain")
                .addCategory(Intent.CATEGORY_DEFAULT).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .setComponent(new ComponentName(TASKS, "org.tasks.voice.VoiceCommandActivity"));
        if (text != null) i.putExtra(Intent.EXTRA_TEXT, text);
        startActivity(i);
        return new JSONObject().put("sent", true);
    }
}
