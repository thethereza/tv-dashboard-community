package dev.dashboard.receiver;

import static org.junit.Assert.*;
import org.json.JSONException;
import org.junit.Test;

public class OverlayCommandTest {
    @Test public void verifiesBearerAndRejectsMissingOrWrongCredentials() {
        var token = "abcdefghijklmnopqrstuvwx";
        assertTrue(OverlayCommand.authorized("Bearer " + token, token));
        assertFalse(OverlayCommand.authorized(null, token));
        assertFalse(OverlayCommand.authorized("Bearer incorrect", token));
        assertFalse(OverlayCommand.authorized("Bearer short", "short"));
    }

    @Test public void parsesPanelFullscreenAndClear() throws Exception {
        assertTrue(OverlayCommand.parse("{\"id\":\"panel:ad-controller\",\"duration\":3}").panel());
        assertFalse(OverlayCommand.parse("{\"id\":\"fullscreen:ad-controller\",\"duration\":3}").panel());
        assertTrue(OverlayCommand.parse("{\"id\":\"fullscreen:clear\",\"duration\":1}").clear());
    }

    @Test public void rejectsUnknownOrOverlongLeases() {
        assertThrows(JSONException.class, () -> OverlayCommand.parse("{\"id\":\"panel:ad-controller\",\"duration\":60}"));
        assertThrows(JSONException.class, () -> OverlayCommand.parse("{\"id\":\"unexpected\",\"duration\":3}"));
    }
}
