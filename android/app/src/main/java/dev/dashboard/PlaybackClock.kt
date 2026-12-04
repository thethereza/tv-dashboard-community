package dev.dashboard

import kotlin.math.abs
import kotlin.math.max

/** Reconcile provider snapshots without replaying a second at every poll. */
internal class PlaybackClock {
    private var signature = ""
    private var identity = ""
    private var anchor = 0.0
    private var anchoredAt = 0L
    private var running = false

    fun observe(track: String, sample: String, position: Double, playing: Boolean, now: Long) {
        val next = "$track|$sample|$position|$playing"
        if (signature == next) return
        val predicted = position(now)
        // Small corrections reflect polling/rounding delay. A larger correction
        // is a seek (including backwards); track and pause changes are exact.
        anchor = if (identity == track && running && playing && abs(position - predicted) <= 2.0)
            max(position, predicted) else position.coerceAtLeast(0.0)
        signature = next
        identity = track
        anchoredAt = now
        running = playing
    }

    fun position(now: Long): Double = anchor + if (running)
        ((now - anchoredAt).coerceAtLeast(0L) / 1000.0).coerceAtMost(3.0) else 0.0
}
