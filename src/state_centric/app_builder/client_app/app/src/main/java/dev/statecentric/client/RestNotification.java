package dev.statecentric.client;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;

import org.json.JSONObject;

import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/**
 * `rest_notification` · device: follows heart.rest (the heart_device test app, exoapp/tests/fixtures/pg). The rest's
 * notification counts down to ends_at and goes away then; a change of ends_at moves it and a deleted rest withdraws
 * it. A rest whose ends_at has passed cannot be shown, so that change is refused.
 */
final class RestNotification implements Functions.Body {
    private static final DateTimeFormatter CLOCK = DateTimeFormatter.ofPattern("HH:mm:ss").withZone(ZoneId.systemDefault());

    @Override
    public String apply(Context ctx, JSONObject change) throws Exception {
        if (change.getString("op").equals("delete")) {
            cancel(ctx, change.getJSONObject("old"));
            return null;
        }
        JSONObject row = change.getJSONObject("new");
        Instant ends = Instant.parse(row.getString("ends_at"));
        if (!ends.isAfter(Instant.now())) {
            return "the rest has already ended (ends_at " + row.getString("ends_at") + ")";
        }
        show(ctx, row.getString("id"), ends);
        return null;
    }

    @Override
    public void undo(Context ctx, JSONObject change) throws Exception {
        if (change.getString("op").equals("insert")) {
            cancel(ctx, change.getJSONObject("new"));
            return;
        }
        JSONObject old = change.getJSONObject("old");
        Instant ends = Instant.parse(old.getString("ends_at"));
        if (ends.isAfter(Instant.now())) {
            show(ctx, old.getString("id"), ends);
        } else {
            cancel(ctx, old);
        }
    }

    private static void show(Context ctx, String id, Instant ends) {
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("rest", "Rest", NotificationManager.IMPORTANCE_DEFAULT));
        Notification n = new Notification.Builder(ctx, "rest")
                .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
                .setContentTitle("Rest")
                .setContentText("ends at " + CLOCK.format(ends))
                .setWhen(ends.toEpochMilli())
                .setShowWhen(true)
                .setUsesChronometer(true)
                .setChronometerCountDown(true)
                .setTimeoutAfter(Math.max(1, ends.toEpochMilli() - System.currentTimeMillis()))
                .build();
        nm.notify("rest:" + id, 1, n);
    }

    private static void cancel(Context ctx, JSONObject row) throws Exception {
        ctx.getSystemService(NotificationManager.class).cancel("rest:" + row.getString("id"), 1);
    }
}
