package dev.dashboard.receiver;

import fi.iki.elonen.NanoHTTPD;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.function.Consumer;
import org.json.JSONException;

/** Single local endpoint for authenticated display leases. */
final class NotifyServer extends NanoHTTPD {
    private final String token;
    private final Consumer<OverlayCommand> display;

    NotifyServer(int port, String token, Consumer<OverlayCommand> display) {
        super(port);
        this.token = token;
        this.display = display;
    }

    @Override public Response serve(IHTTPSession session) {
        Map<String, String> headers = session.getHeaders();
        if (session.getMethod() != Method.POST || !"/notify".equals(session.getUri())) {
            return response(Response.Status.NOT_FOUND, false);
        }
        if (!OverlayCommand.authorized(headers.get("authorization"), token)) {
            return response(Response.Status.UNAUTHORIZED, false);
        }
        try {
            int size = Integer.parseInt(headers.getOrDefault("content-length", "0"));
            if (size <= 0 || size > 16384 || headers.containsKey("transfer-encoding")) {
                return response(Response.Status.BAD_REQUEST, false);
            }
            byte[] bytes = new byte[size];
            int offset = 0;
            while (offset < size) {
                int n = session.getInputStream().read(bytes, offset, size - offset);
                if (n < 0) return response(Response.Status.BAD_REQUEST, false);
                offset += n;
            }
            display.accept(OverlayCommand.parse(new String(bytes, StandardCharsets.UTF_8)));
            return response(Response.Status.OK, true);
        } catch (JSONException | IOException | NumberFormatException invalid) {
            return response(Response.Status.BAD_REQUEST, false);
        }
    }

    private static Response response(Response.Status status, boolean ok) {
        var value = newFixedLengthResponse(status, "application/json", ok ? "{\"success\":true}" : "{\"success\":false}");
        value.closeConnection(true);
        return value;
    }
}
