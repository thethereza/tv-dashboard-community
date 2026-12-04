package dev.dashboard.receiver;

import static org.junit.Assert.*;
import java.net.URI;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.Test;

public class NotifyServerTest {
    @Test public void authenticatedPayloadReachesDisplayAndClear() throws Exception {
        String token = "demo0123456789abcdefghijklmn";
        var commands = new CopyOnWriteArrayList<OverlayCommand>();
        NotifyServer server = new NotifyServer(0, token, commands::add);
        server.start(1500, true);
        try {
            String url = "http://127.0.0.1:" + server.getListeningPort() + "/notify";
            String panel = "{\"id\":\"panel:ad-controller\",\"duration\":3}";
            assertEquals(401, send(url, "wrong", panel));
            assertEquals(400, send(url, token, "{\"id\":\"panel:ad-controller\",\"duration\":99}"));
            assertTrue(commands.isEmpty());
            assertEquals(200, send(url, token, panel));
            assertEquals(200, send(url, token, "{\"id\":\"fullscreen:clear\",\"duration\":1}"));
            assertEquals(2, commands.size());
            assertTrue(commands.get(0).panel());
            assertTrue(commands.get(1).clear());
        } finally {
            server.stop();
        }
    }

    @Test public void restoresOnlyOwnedAndUnchangedOrPendingMute() {
        assertTrue(AudioOwnership.shouldRestore(true, false, true, 4, 4));
        assertTrue(AudioOwnership.shouldRestore(true, true, true, -1, 4));
        assertFalse(AudioOwnership.shouldRestore(true, false, true, 4, 6));
        assertFalse(AudioOwnership.shouldRestore(false, false, true, 4, 4));
        assertFalse(AudioOwnership.shouldRestore(true, false, false, 4, 4));
    }

    private static int send(String url, String token, String body) throws Exception {
        var connection = (HttpURLConnection) URI.create(url).toURL().openConnection();
        connection.setConnectTimeout(2000);
        connection.setReadTimeout(2000);
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Authorization", "Bearer " + token);
        connection.setDoOutput(true);
        byte[] data = body.getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(data.length);
        try {
            try (var stream = connection.getOutputStream()) {
                stream.write(data);
            }
            return connection.getResponseCode();
        } finally {
            connection.disconnect();
        }
    }
}
