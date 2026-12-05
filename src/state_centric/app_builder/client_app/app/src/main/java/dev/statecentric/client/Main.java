package dev.statecentric.client;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** Starts the service that follows the server's runtime rows, and closes: the app has no screen. */
public final class Main extends Activity {
    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        startForegroundService(new Intent(this, Follow.class));
        finish();
    }
}
