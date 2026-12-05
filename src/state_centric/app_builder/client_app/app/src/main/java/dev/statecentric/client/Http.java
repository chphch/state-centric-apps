package dev.statecentric.client;

import android.content.Context;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** The device's requests to the app server. */
final class Http {
    private Http() {
    }

    /** files/device.json: {"url": "http://10.0.2.2:<port>", "token": "<device token>"}; deploy.py writes it. */
    static final class Config {
        final String url;
        final String token;

        private Config(String url, String token) {
            this.url = url;
            this.token = token;
        }

        static Config read(Context ctx) throws Exception {
            File f = new File(ctx.getFilesDir(), "device.json");
            if (!f.exists()) {
                return null;
            }
            try (InputStream in = new FileInputStream(f)) {
                JSONObject o = new JSONObject(new String(readAll(in), StandardCharsets.UTF_8));
                return new Config(o.getString("url"), o.getString("token"));
            }
        }
    }

    static final class Reply {
        final int status;
        final String body;

        Reply(int status, String body) {
            this.status = status;
            this.body = body;
        }
    }

    static Reply call(String method, String url, String token, String body, int timeoutMs) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setRequestMethod(method);
            c.setConnectTimeout(5_000);
            c.setReadTimeout(timeoutMs);
            c.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null) {
                byte[] data = body.getBytes(StandardCharsets.UTF_8);
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                c.setFixedLengthStreamingMode(data.length);
                try (OutputStream out = c.getOutputStream()) {
                    out.write(data);
                }
            }
            int status = c.getResponseCode();
            InputStream in = status >= 400 ? c.getErrorStream() : (status == 204 ? null : c.getInputStream());
            String text = in == null ? "" : new String(readAll(in), StandardCharsets.UTF_8);
            return new Reply(status, text);
        } finally {
            c.disconnect();
        }
    }

    private static byte[] readAll(InputStream in) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        for (int n; (n = in.read(buf)) > 0; ) {
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }
}
