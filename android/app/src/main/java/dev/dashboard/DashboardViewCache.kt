package dev.dashboard

import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.Executors

/** The disk snapshot is only usable by the connection that fetched it. */
internal class DashboardViewCache(directory: File, endpoint: String, token: String) {
    private val file = AtomicFile(File(directory, "dashboard-view.json"))
    private val connection = dashboardCacheConnection(endpoint, token)

    fun read(): JSONObject? = synchronized(diskLock) {
        runCatching {
            file.openRead().use { input ->
                if (input.channel.size() > MAX_SNAPSHOT_BYTES) return@use null
                val envelope = JSONObject(input.readBytes().toString(Charsets.UTF_8))
                if (envelope.optInt("version") != VERSION ||
                    envelope.optString("connection") != connection
                ) {
                    return@use null
                }
                envelope.optJSONObject("view")?.let(::dashboardCacheSnapshot)
            }
        }.getOrNull()
    }

    fun save(document: JSONObject) {
        writer.execute {
            val snapshot = dashboardCacheSnapshot(document) ?: return@execute
            val contents = JSONObject().put("version", VERSION)
                .put("connection", connection).put("view", snapshot)
                .toString().toByteArray(Charsets.UTF_8)
            if (contents.size > MAX_SNAPSHOT_BYTES) return@execute

            synchronized(diskLock) {
                try {
                    val output = file.startWrite()
                    try {
                        output.write(contents)
                        file.finishWrite(output)
                    } catch (error: IOException) {
                        file.failWrite(output)
                    }
                } catch (_: IOException) {
                    // Disk caching is optional when storage is unavailable.
                }
            }
        }
    }

    fun clear() {
        writer.execute {
            synchronized(diskLock) {
                if (read() != null) file.delete()
            }
        }
    }

    private companion object {
        const val VERSION = 1
        const val MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024
        val diskLock = Any()
        val writer = Executors.newSingleThreadExecutor()
    }
}

internal fun dashboardCacheConnection(endpoint: String, token: String): String =
    MessageDigest.getInstance("SHA-256")
        .digest((endpoint.trim().trimEnd('/') + "\u0000" + token).toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it) }

internal fun isPublicDashboardView(document: JSONObject): Boolean {
    val id = document.optString("id")
    return id.isNotBlank() && id != "email" && !id.startsWith("email:") &&
        id != "screensaver" && !document.optBoolean("dismiss") &&
        document.optJSONArray("panels") != null
}

/** Build a separate snapshot without private panels, streams or one-shot effects. */
internal fun dashboardCacheSnapshot(document: JSONObject): JSONObject? {
    if (!isPublicDashboardView(document)) return null
    val snapshot = JSONObject(document.toString())
    val panels = snapshot.getJSONArray("panels")
    val safePanels = JSONArray()
    val panelIds = mutableSetOf<String>()
    for (index in 0 until panels.length()) {
        val panel = panels.optJSONObject(index) ?: return null
        val id = panel.optString("id")
        val action = panel.optString("action_id")
        if (id.isBlank() || action.isBlank() || !panelIds.add(id)) return null
        if (id == "email" || id.startsWith("email:") ||
            panel.optString("type") in setOf("email", "email_detail") ||
            action.startsWith("email")
        ) continue
        panel.remove("stream_url")
        safePanels.put(panel)
    }
    snapshot.put("panels", safePanels)
    snapshot.remove("open_url")
    snapshot.remove("dismiss")
    return snapshot
}
