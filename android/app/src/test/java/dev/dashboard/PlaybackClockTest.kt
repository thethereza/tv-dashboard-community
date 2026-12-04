package dev.dashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaybackClockTest {
    @Test fun pollingAcrossSecondBoundariesNeverReplaysASecond() {
        val clock = PlaybackClock()
        clock.observe("song", "1", 10.9, true, 0)
        assertEquals(11, clock.position(200).toInt())
        clock.observe("song", "2", 10.95, true, 250)
        assertEquals(11, clock.position(250).toInt())
        clock.observe("song", "3", 11.0, true, 500)
        assertTrue(clock.position(500) >= 11.15)
    }

    @Test fun newSnapshotDoesNotAddThePreviousInterpolationTwice() {
        val clock = PlaybackClock()
        clock.observe("song", "1", 10.0, true, 0)
        clock.observe("song", "2", 11.0, true, 1000)
        assertEquals(11.0, clock.position(1000), .001)
    }

    @Test fun repeatedSnapshotDoesNotRestartOrExtendTheClock() {
        val clock = PlaybackClock()
        clock.observe("song", "1", 10.0, true, 0)
        clock.observe("song", "1", 10.0, true, 1000)
        assertEquals(12.0, clock.position(2000), .001)
        assertEquals(13.0, clock.position(10000), .001)
    }

    @Test fun seekingTrackChangesAndPausingRemainAuthoritative() {
        val clock = PlaybackClock()
        clock.observe("song", "1", 40.0, true, 0)
        clock.observe("song", "2", 12.0, true, 1000)
        assertEquals(12.0, clock.position(1000), .001)
        clock.observe("other", "3", 0.0, true, 1100)
        assertEquals(0.0, clock.position(1100), .001)
        clock.observe("other", "4", .2, false, 1500)
        assertEquals(.2, clock.position(5000), .001)
        clock.observe("other", "5", .2, true, 5000)
        assertEquals(1.2, clock.position(6000), .001)
    }
}
