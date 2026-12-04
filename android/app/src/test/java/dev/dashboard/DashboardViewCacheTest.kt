package dev.dashboard

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertNull
import org.junit.Test

class DashboardViewCacheTest {
    @Test
    fun snapshotRemovesPrivatePanelsAndOneShotEffects() {
        val original = JSONObject(
            """
            {
              "id": "home",
              "open_url": "https://example.com",
              "dismiss": false,
              "panels": [
                {"id":"conditions","type":"weather","action_id":"weather"},
                {"id":"email","type":"text","action_id":"other","data":{"body":"private"}},
                {"id":"inbox","type":"email","action_id":"other"},
                {"id":"misc","type":"email_detail","action_id":"other"},
                {"id":"shortcut","type":"text","action_id":"email:abc"},
                {"id":"camera","type":"camera","action_id":"camera","stream_url":"rtsp://user:password@camera.test"}
              ]
            }
            """.trimIndent()
        )
        val snapshot = requireNotNull(dashboardCacheSnapshot(original))
        val panels = snapshot.getJSONArray("panels")
        assertNotSame(original, snapshot)
        assertEquals(2, panels.length())
        assertEquals("conditions", panels.getJSONObject(0).getString("id"))
        assertEquals("camera", panels.getJSONObject(1).getString("id"))
        assertFalse(panels.getJSONObject(1).has("stream_url"))
        assertFalse(snapshot.has("open_url"))
        assertFalse(snapshot.has("dismiss"))
        assertEquals(6, original.getJSONArray("panels").length())
    }

    @Test
    fun privateTransientAndMalformedViewsCannotBeRestored() {
        for (screen in listOf("email", "email:message", "screensaver", "")) {
            assertNull(dashboardCacheSnapshot(JSONObject().put("id", screen).put("panels", JSONArray())))
        }
        assertNull(dashboardCacheSnapshot(JSONObject("""{"id":"home","dismiss":true,"panels":[]}""")))
        assertNull(dashboardCacheSnapshot(JSONObject("""{"id":"home","panels":["unreadable"]}""")))
    }

    @Test
    fun connectionKeyChangesWithAddressOrCredentials() {
        val endpoint = "http://dashboard.test"
        val key = dashboardCacheConnection(endpoint, "token")
        assertEquals(key, dashboardCacheConnection("$endpoint/", "token"))
        assertNotEquals(key, dashboardCacheConnection("$endpoint/staging", "token"))
        assertNotEquals(key, dashboardCacheConnection(endpoint, "other-token"))
    }
}
