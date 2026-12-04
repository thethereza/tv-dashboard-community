package dev.dashboard.receiver;

import android.app.*;
import android.content.Intent;
import android.os.IBinder;
import android.provider.Settings;
import fi.iki.elonen.NanoHTTPD;
import java.io.IOException;

public final class ReceiverService extends Service {
    static final String PREFS = "receiver_settings";
    static final String CHANNEL = "receiver";
    private NanoHTTPD server;

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        stopListener();
        var prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String token = prefs.getString("token", "");
        int port = prefs.getInt("port", 5002);
        if (token.length() < 24 || !Settings.canDrawOverlays(this)) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        var channel = new NotificationChannel(CHANNEL, "Overlay receiver", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        var settings = PendingIntent.getActivity(this, 0, new Intent(this, SetupActivity.class),
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        startForeground(1, new Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_media_play).setContentTitle("TV overlay receiver")
            .setContentText("Listening on the configured local network port").setContentIntent(settings).build());
        FullscreenLayer.recover(this);
        server = new NotifyServer(port, token, command -> FullscreenLayer.present(this, command));
        try {
            server.start(1500, true);
        } catch (IOException unavailable) {
            android.util.Log.w("DashboardOverlay", "Could not bind receiver port", unavailable);
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        return START_STICKY;
    }

    private void stopListener() {
        if (server != null) {
            server.stop();
            server = null;
        }
        FullscreenLayer.shutdown(this);
    }

    @Override public void onDestroy() {
        stopListener();
        super.onDestroy();
    }
}
