package dev.dashboard.receiver;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.widget.*;

public final class SetupActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        var prefs = getSharedPreferences(ReceiverService.PREFS, MODE_PRIVATE);
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(48, 32, 48, 32);
        setContentView(form);
        var intro = new TextView(this);
        intro.setText("TV Dashboard Overlay Receiver\nUse a trusted, isolated TV network. Start the receiver after powering on the TV.");
        form.addView(intro);
        EditText token = new EditText(this);
        token.setHint("Shared token (24 characters or more)");
        token.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        token.setText(prefs.getString("token", ""));
        form.addView(token);
        EditText port = new EditText(this);
        port.setHint("Local listening port");
        port.setInputType(InputType.TYPE_CLASS_NUMBER);
        port.setText(String.valueOf(prefs.getInt("port", 5002)));
        form.addView(port);
        Button permission = new Button(this);
        permission.setText("Grant overlay permission");
        permission.setOnClickListener(view -> {
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())));
            } catch (android.content.ActivityNotFoundException unavailable) {
                Toast.makeText(this, "Grant display-over-other-apps permission in device settings or via authorized ADB.", Toast.LENGTH_LONG).show();
            }
        });
        form.addView(permission);
        Button start = new Button(this);
        start.setText("Save and start receiver");
        start.setOnClickListener(view -> {
            String value = token.getText().toString().trim();
            if (!value.matches("[A-Za-z0-9_-]{24,128}")) {
                token.setError("Use 24–128 letters, digits, hyphens or underscores");
                return;
            }
            int number;
            try { number = Integer.parseInt(port.getText().toString()); }
            catch (NumberFormatException invalid) { number = -1; }
            if (number < 1024 || number > 65535) {
                port.setError("Enter a port between 1024 and 65535");
                return;
            }
            if (!Settings.canDrawOverlays(this)) {
                permission.requestFocus();
                return;
            }
            prefs.edit().putString("token", value).putInt("port", number).apply();
            startForegroundService(new Intent(this, ReceiverService.class));
        });
        form.addView(start);
        Button stop = new Button(this);
        stop.setText("Stop receiver");
        stop.setOnClickListener(view -> stopService(new Intent(this, ReceiverService.class)));
        form.addView(stop);
    }
}
