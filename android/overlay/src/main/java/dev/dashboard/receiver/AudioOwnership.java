package dev.dashboard.receiver;

/** A user-muted or independently changed stream is left alone. */
final class AudioOwnership {
    private AudioOwnership() {}

    static boolean shouldRestore(boolean owned, boolean pending, boolean muted,
                                 int storedVolume, int actualVolume) {
        return owned && muted && (pending || storedVolume == actualVolume);
    }
}
