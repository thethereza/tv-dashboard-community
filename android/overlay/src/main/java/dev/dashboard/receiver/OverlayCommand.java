package dev.dashboard.receiver;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.json.JSONException;
import org.json.JSONObject;

record OverlayCommand(boolean clear, boolean panel, String title, String message, int seconds) {
    static boolean authorized(String header, String token) {
        return token != null && token.length() >= 24 && header != null &&
            MessageDigest.isEqual(header.getBytes(StandardCharsets.UTF_8),
                ("Bearer " + token).getBytes(StandardCharsets.UTF_8));
    }

    static OverlayCommand parse(String body) throws JSONException {
        JSONObject value = new JSONObject(body);
        String id = value.getString("id");
        boolean clear = id.equals("fullscreen:clear");
        boolean panel = id.equals("panel:ad-controller");
        if (!clear && !panel && !id.equals("fullscreen:ad-controller")) {
            throw new JSONException("Unknown overlay command");
        }
        Object lease = value.get("duration");
        if (!(lease instanceof Integer)) throw new JSONException("Expected integer lease");
        int seconds = (Integer) lease;
        String title = value.optString("title", "");
        String message = value.optString("message", "");
        if (seconds < 1 || seconds > 5 || title.length() > 512 || message.length() > 12000) {
            throw new JSONException("Command exceeds limits");
        }
        return new OverlayCommand(clear, panel, title, message, seconds);
    }
}
