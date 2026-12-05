package dev.statecentric.client;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Follows the server's runtime rows (../../README.md, step 3, client app). It asks the app server for the runtime
 * changes of a COMMIT (GET /device/next), applies them with the device-side functions of the minimal code library
 * (Functions), and answers whether it applied them (POST /device/answer); the server commits only after an
 * "applied". When the server answers 409, the COMMIT stopped waiting and rolled back, so the app undoes what it
 * applied. The server's address and the device token are in files/device.json, read before every request.
 */
public final class Follow extends Service {
    static final String TAG = "statecentric";
    private volatile boolean running;
    private Thread loop;

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("follow", "Following the app's state",
                NotificationManager.IMPORTANCE_MIN));
        Notification n = new Notification.Builder(this, "follow")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle(BuildConfig.APP + ": following the app's state")
                .build();
        startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        if (loop == null) {
            running = true;
            loop = new Thread(this::follow, "follow");
            loop.start();
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        if (loop != null) {
            loop.interrupt();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void follow() {
        Log.i(TAG, "following " + BuildConfig.APP);
        while (running) {
            try {
                Http.Config c = Http.Config.read(this);
                if (c == null) {
                    Log.w(TAG, "no files/device.json yet");
                    Thread.sleep(2000);
                    continue;
                }
                Http.Reply next = Http.call("GET", c.url + "/device/next?wait=25", c.token, null, 35_000);
                if (next.status == 204) {
                    continue;
                }
                if (next.status != 200) {
                    Log.w(TAG, "next: HTTP " + next.status + " " + next.body);
                    Thread.sleep(2000);
                    continue;
                }
                JSONObject batch = new JSONObject(next.body);
                String id = batch.getString("id");
                JSONArray changes = batch.getJSONArray("changes");
                String refused = Functions.apply(this, changes);
                JSONObject answer = new JSONObject().put("id", id).put("applied", refused == null)
                        .put("reason", refused == null ? JSONObject.NULL : refused);
                Http.Reply reply = Http.call("POST", c.url + "/device/answer", c.token, answer.toString(), 15_000);
                Log.i(TAG, "batch " + id + ": " + changes.length() + " change(s) "
                        + (refused == null ? "applied" : "refused: " + refused) + "; server " + reply.status);
                if (reply.status == 409 && refused == null) {
                    Functions.undo(this, changes);
                    Log.i(TAG, "batch " + id + ": the server had stopped waiting, so the changes were undone");
                }
            } catch (InterruptedException e) {
                return;
            } catch (Exception e) {
                Log.w(TAG, "follow: " + e);
                try {
                    Thread.sleep(2000);
                } catch (InterruptedException stop) {
                    return;
                }
            }
        }
    }
}
