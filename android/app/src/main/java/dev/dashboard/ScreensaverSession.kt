package dev.dashboard

import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.IOException

internal class ScreensaverSession(private val canEnter: () -> Boolean) {
    private val handler = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var refresh: Job? = null
    private var connection: Pair<String, String>? = null
    var spec by mutableStateOf<ScreensaverSpec?>(null)
        private set
    var showing by mutableStateOf(false)
        private set

    private val idle = object : Runnable {
        override fun run() {
            if (!enter() && refresh != null && spec != null && !showing) {
                handler.postDelayed(this, 1_000)
            }
        }
    }

    fun resume(endpoint: String, token: String) {
        val next = endpoint to token
        if (refresh != null && connection == next) return
        pause()
        if (connection != next) spec = null
        connection = next
        refresh = scope.launch {
            while (true) {
                val previous = spec
                try {
                    spec = loadScreensaver(endpoint, token)
                    if (spec == null && showing) dismiss()
                } catch (_: IOException) {
                    // Keep the last layout and let the player retry the stream.
                }
                if (previous?.idleSeconds != spec?.idleSeconds) interaction()
                delay(60_000)
            }
        }
        interaction()
    }

    fun interaction() {
        handler.removeCallbacks(idle)
        if (refresh != null && !showing) {
            spec?.let { handler.postDelayed(idle, it.idleSeconds * 1_000L) }
        }
    }

    fun enter(): Boolean {
        if (spec == null || !canEnter()) return false
        handler.removeCallbacks(idle)
        showing = true
        return true
    }

    fun dismiss() {
        showing = false
        interaction()
    }

    fun pause() {
        refresh?.cancel()
        refresh = null
        dismiss()
    }

    fun close() {
        pause()
        scope.cancel()
    }
}
