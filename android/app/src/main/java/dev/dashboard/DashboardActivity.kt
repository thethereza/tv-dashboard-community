package dev.dashboard

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.util.UUID
import java.util.concurrent.TimeUnit

class DashboardActivity : ComponentActivity() {
    private var musicNavigation = MusicNavigation()
    private var musicRequestKey = ""
    private var musicRequestId = ""
    private val http = OkHttpClient.Builder().readTimeout(60, TimeUnit.SECONDS).build()
    private val handler = Handler(Looper.getMainLooper())
    private val privacy = EmailPrivacy()
    private var widgetEpoch = 0
    private var document by mutableStateOf<JSONObject?>(null)
    private var status by mutableStateOf("Connecting…")
    private var renderSession by mutableStateOf(0)
    private var lastPublicDocument: JSONObject? = null
    private var cache: DashboardViewCache? = null
    private var refreshCall: Call? = null
    private var busy = false
    private var active = false
    private var endpoint = ""
    private var token = ""
    private var pendingSnapshot: JSONObject? = null
    private val savePendingSnapshot = Runnable { flushSnapshot() }
    private var saverPages by mutableStateOf<List<JSONObject>>(emptyList())
    private var saverDetailCall: Call? = null
    private var saverDetailError by mutableStateOf<String?>(null)
    private var saverDetailRetry by mutableStateOf<(() -> Unit)?>(null)
    private val saverEmailPrivacy = EmailPrivacy()
    private var saverEmail by mutableStateOf<JSONObject?>(null)
    private var saverEmailCall: Call? = null
    private val refreshSaverEmail = Runnable { loadSaverEmail() }
    private val screensaver = ScreensaverSession {
        active && hasWindowFocus() && !busy && !privacy.revealed && document != null
    }

    private val widgets = WidgetUpdates(
        { endpoint }, { token }, { saverPages.lastOrNull() ?: document }, { privacy.revealed },
        { "$widgetEpoch:${privacy.generation}" },
        { active && !busy && refreshCall == null && saverDetailCall == null }
    ) { updated ->
        if (saverPages.isEmpty()) present(updated, fromWidgets = true)
        else saverPages = saverPages.dropLast(1) + updated
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!loadConnection()) return
        if (!Settings.canDrawOverlays(this)) {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
        }
        setContent {
            val spec = screensaver.spec
            if (screensaver.showing && spec != null) {
                BackHandler { backFromScreensaver() }
                DisposableEffect(Unit) {
                    window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    onDispose {
                        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                        clearSaverDetails()
                    }
                }
                val page = saverPages.lastOrNull()
                DashboardScreensaver(
                    spec, endpoint, token,
                    onOpenDetail = { openSaverDetail(it) },
                    detailError = saverDetailError,
                    onRetryDetail = saverDetailRetry,
                    email = saverEmail,
                    onRemoteKey = { handleSaverKey(it) },
                    detail = if (page == null) null else {
                        {
                            DashboardScreen(
                                page, "", overVideo = true, onBack = { backFromScreensaver() },
                                onValueAction = { id, value -> openSaverDetail(id, value) },
                            ) { openSaverDetail(it) }
                        }
                    },
                )
            } else key(renderSession) {
                BackHandler { if (document?.optBoolean("detail") == true) fetch("back") else finish() }
                DashboardScreen(
                    document, status, onRetry = { fetch(null) },
                    onValueAction = { id, value -> fetch(id, value) },
                    onRemoteKey = { event ->
                        if (privacy.key(event, document?.optString("id") == "home")) {
                            cancelRequests()
                            fetch(null)
                        }
                    },
                    onScreensaver = if (spec != null && document?.optString("id") == "home" && !privacy.revealed) {
                        { screensaver.enter() }
                    } else null
                ) { fetch(it) }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (token.isBlank()) return
        active = true
        refresh()
        widgets.start()
        screensaver.resume(endpoint, token)
        startOverlay()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        screensaver.dismiss()
        resetPrivacy()
        val previousConnection = endpoint to token
        if (!loadConnection()) return
        startService(Intent(this, OverlayService::class.java).setAction("dev.dashboard.HIDE_OVERLAY"))
        if (active) {
            refresh()
            widgets.start()
            screensaver.resume(endpoint, token)
            if (previousConnection != (endpoint to token)) startOverlay()
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus) clearSaverEmail()
        if (!hasFocus && privacy.revealed) resetPrivacy()
        if (hasFocus && active) {
            screensaver.interaction()
            widgets.start()
            if (document == null) refresh()
        }
    }

    override fun onPause() {
        active = false
        screensaver.pause()
        resetPrivacy()
        super.onPause()
    }

    override fun onDestroy() {
        screensaver.close()
        widgets.stop()
        flushSnapshot()
        handler.removeCallbacksAndMessages(null)
        cancelRequests()
        super.onDestroy()
    }

    override fun onUserInteraction() {
        super.onUserInteraction()
        screensaver.interaction()
    }

    private fun handleSaverKey(event: android.view.KeyEvent) {
        if (screensaver.showing && saverEmailPrivacy.key(event, saverPages.isEmpty())) {
            saverEmail = saverEmailStatus("Loading email…")
            loadSaverEmail()
        }
    }

    override fun onKeyUp(keyCode: Int, event: android.view.KeyEvent): Boolean {
        if (keyCode == android.view.KeyEvent.KEYCODE_MENU) {
            startActivity(Intent(this, ConnectionActivity::class.java))
            finish()
            return true
        }
        return super.onKeyUp(keyCode, event)
    }

    private fun loadConnection(): Boolean {
        val prefs = getSharedPreferences("connection", 0)
        val address = prefs.getString("backend", "")
            .orEmpty().trim().trimEnd('/')
        val secret = prefs.getString("token", "").orEmpty()
        if (secret.isBlank()) {
            startActivity(Intent(this, ConnectionActivity::class.java))
            finish()
            return false
        }
        if (endpoint != address || token != secret || cache == null) {
            flushSnapshot()
            endpoint = address
            token = secret
            prefs.edit().putString("backend", endpoint).putString("token", token).apply()
            cache = DashboardViewCache(noBackupFilesDir, endpoint, token)
            lastPublicDocument = cache?.read()
            document = lastPublicDocument
            status = if (document == null) "Connecting…" else ""
            musicNavigation = MusicNavigation()
            musicRequestKey = ""
            renderSession++
        }
        return true
    }

    private fun startOverlay() {
        if (Settings.canDrawOverlays(this)) {
            startForegroundService(
                Intent(this, OverlayService::class.java).putExtra("backend", endpoint).putExtra("token", token)
            )
        }
    }

    private fun cancelRequests() {
        refreshCall = null
        clearSaverDetails()
        http.dispatcher.cancelAll()
        busy = false
    }

    private fun clearSaverDetails() {
        clearSaverEmail()
        saverDetailCall?.cancel()
        saverDetailCall = null
        saverPages = emptyList()
        saverDetailError = null
        saverDetailRetry = null
        widgetEpoch++
    }

    private fun clearSaverEmail() {
        handler.removeCallbacks(refreshSaverEmail)
        saverEmailCall?.cancel()
        saverEmailCall = null
        saverEmail = null
        saverEmailPrivacy.reset()
    }

    private fun loadSaverEmail() {
        if (!active || !screensaver.showing || !hasWindowFocus() || !saverEmailPrivacy.revealed) return
        val request = request("/widgets?screen_id=home&groups=emails&screensaver_email=true")
            .header("X-Dashboard-Private", "email").build()
        saverEmailCall = enqueue(request) { call, _, result ->
            if (saverEmailCall !== call || !screensaver.showing || !saverEmailPrivacy.revealed) return@enqueue
            saverEmailCall = null
            val panel = result?.optJSONArray("panels")?.optJSONObject(0)
            saverEmail = panel?.takeIf { it.optString("id") == "email" }
                ?: saverEmailStatus("Email unavailable")
            handler.postDelayed(refreshSaverEmail, 5_000)
        }
    }

    private fun saverEmailStatus(message: String): JSONObject = JSONObject()
        .put("title", "Email").put("data", JSONObject().put("empty", message))

    private fun backFromScreensaver() {
        if (saverDetailCall != null) {
            saverDetailCall?.cancel()
            saverDetailCall = null
            return
        }
        if (saverPages.isNotEmpty()) {
            saverPages = saverPages.dropLast(1)
            widgetEpoch++
        } else {
            screensaver.dismiss()
        }
    }

    private fun openSaverDetail(action: String, value: Any? = null, previous: List<JSONObject> = saverPages) {
        if (!active || !screensaver.showing || saverDetailCall != null) return
        if (action == "back") {
            backFromScreensaver()
            return
        }
        if (!isSaverDetail(action)) return

        saverDetailError = null
        saverDetailRetry = null
        val payload = JSONObject().put("action_id", action).put("value", value)
            .put("request_id", UUID.randomUUID().toString())
            .put("screen_id", previous.lastOrNull()?.optString("id") ?: "home")
        val request = request("/actions")
            .post(payload.toString().toRequestBody("application/json".toMediaType())).build()
        widgetEpoch++
        saverDetailCall = enqueue(request) { call, _, result ->
            if (saverDetailCall !== call || !active || !screensaver.showing) return@enqueue
            saverDetailCall = null
            val id = result?.optString("id").orEmpty()
            if (result == null || !isSaverDetail(id)) {
                showSaverDetailFailure(action, value, previous)
                return@enqueue
            }
            val url = result.optString("open_url")
            if (url.isNotBlank() && !openDashboardUrl(url)) {
                showSaverDetailFailure(action, value, previous)
                return@enqueue
            }
            val history = if (id == previous.lastOrNull()?.optString("id")) previous.dropLast(1) else previous
            saverPages = history + result
        }
    }

    private fun showSaverDetailFailure(action: String, value: Any?, previous: List<JSONObject>) {
        saverPages = emptyList()
        saverDetailError = "Could not open this view. Try again."
        saverDetailRetry = { openSaverDetail(action, value, previous) }
    }

    private fun resetPrivacy() {
        widgets.stop()
        flushSnapshot()
        cancelRequests()
        if (privacy.revealed) {
            document = lastPublicDocument
            renderSession++
        }
        privacy.reset()
    }

    private fun present(result: JSONObject, fromWidgets: Boolean = false) {
        val visible = privacy.filter(result) ?: return
        document = visible
        if (privacy.revealed || !isPublicDashboardView(visible)) return
        lastPublicDocument = visible
        if (fromWidgets) {
            if (pendingSnapshot == null) handler.postDelayed(savePendingSnapshot, 15_000)
            pendingSnapshot = visible
        } else {
            handler.removeCallbacks(savePendingSnapshot)
            pendingSnapshot = null
            cache?.save(visible)
        }
    }

    private fun flushSnapshot() {
        handler.removeCallbacks(savePendingSnapshot)
        pendingSnapshot?.let { cache?.save(it) }
        pendingSnapshot = null
    }

    private fun discardPublicView() {
        handler.removeCallbacks(savePendingSnapshot)
        pendingSnapshot = null
        lastPublicDocument = null
        cache?.clear()
    }

    private fun refresh(screenId: String = document?.optString("id") ?: "home") {
        if (!active || busy || refreshCall != null) return
        val generation = privacy.generation
        widgetEpoch++
        if (document == null) status = "Loading…"
        val request = request("/screen?screen_id=" + Uri.encode(screenId)).build()
        refreshCall = enqueue(request) { call, code, result ->
            if (generation != privacy.generation || !active || refreshCall !== call) return@enqueue
            refreshCall = null
            when {
                result != null -> acceptResult(screenId, null, result)
                code == 401 || code == 403 -> invalidateConnection()
                screenId != "home" && (code == 400 || code == 404) -> {
                    if (!privacy.revealed) discardPublicView()
                    document = null
                    refresh("home")
                }
                else -> showRequestFailure(code)
            }
        }
    }

    private fun fetch(requested: String?, value: Any? = null) {
        if (requested == null) {
            refresh()
            return
        }
        if (requested.startsWith("launch:")) {
            val error = launchDashboardApp(document, requested)
            if (error == null) finish() else status = error
            return
        }
        if (!active || busy) return

        refreshCall?.cancel()
        refreshCall = null
        val previous = document?.optString("id") ?: "home"
        val (action, actionValue) = musicNavigation.destination(requested, previous, value)
        val musicKey = "$action:${actionValue ?: ""}:$previous"
        val isMusic = action.orEmpty().startsWith("library:play-") ||
            action.orEmpty().startsWith("library:add-")
        if (isMusic && musicRequestKey != musicKey) {
            musicRequestKey = musicKey
            musicRequestId = UUID.randomUUID().toString()
        }
        val requestId = if (isMusic) musicRequestId else UUID.randomUUID().toString()
        val payload = JSONObject().put("action_id", action).put("value", actionValue)
            .put("request_id", requestId).put("screen_id", previous)
        val request = request("/actions")
            .post(payload.toString().toRequestBody("application/json".toMediaType()))
            .build()

        val generation = privacy.generation
        widgetEpoch++
        busy = true
        if (document == null) status = "Loading…"
        enqueue(request) { _, code, result ->
            if (generation != privacy.generation || !active) return@enqueue
            busy = false
            when {
                result != null -> acceptResult(previous, action, result)
                code == 401 -> invalidateConnection()
                else -> showRequestFailure(code)
            }
        }
    }

    private fun invalidateConnection() {
        discardPublicView()
        privacy.reset()
        document = null
        status = "Dashboard authorization failed"
        renderSession++
    }

    private fun request(path: String): Request.Builder {
        return Request.Builder().url(endpoint + path).header("Authorization", "Bearer $token").apply {
            if (privacy.revealed) header("X-Dashboard-Private", "email")
        }
    }

    private fun enqueue(request: Request, complete: (Call, Int?, JSONObject?) -> Unit): Call {
        val call = http.newCall(request)
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                runOnUiThread { complete(call, null, null) }
            }

            override fun onResponse(call: Call, response: Response) {
                response.use {
                    val result = if (it.isSuccessful) runCatching {
                        JSONObject(it.body?.string().orEmpty())
                    }.getOrNull() else null
                    runOnUiThread { complete(call, it.code, result) }
                }
            }
        })
        return call
    }

    private fun acceptResult(previous: String, action: String?, result: JSONObject) {
        if (action != null) musicRequestKey = ""
        if (result.optBoolean("dismiss")) {
            finish()
        } else {
            musicNavigation.accept(previous, result.optString("id"), action)
            present(result)
        }
        status = if (result.optString("open_url").isNotBlank() && !openDashboardUrl(result.getString("open_url"))) {
            "Browser could not be opened"
        } else {
            "Your home, at a glance"
        }
    }

    private fun showRequestFailure(code: Int?) {
        status = if (code == null) "Offline · retry by selecting a panel" else "Backend request failed"
    }

    private companion object {
        fun isSaverDetail(id: String): Boolean =
            id == "weather" || id == "agenda" || id == "news" ||
                id.startsWith("event:") || id.startsWith("news:")
    }
}
