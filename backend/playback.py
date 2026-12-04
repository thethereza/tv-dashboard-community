"""Serialize dashboard playback handoffs without destroying either source's queue."""

from contextlib import contextmanager
import threading
import time

try:
    from .integrations import enabled
except ImportError:
    from integrations import enabled

lock = threading.RLock()


def mark_paused(source):
    try:
        from .providers import content
    except ImportError:
        from providers import content
    content.mark_paused(source)


class PlaybackConflict(OSError):
    """The previous source could not be silenced, so the new one must not start."""


def pause_other(config, target):
    """Pause explicitly, never toggle: an already paused source stays paused."""
    if target not in {'mpd', 'spotify'}:
        raise ValueError('Unknown playback source')
    other = 'spotify' if target == 'mpd' else 'mpd'
    if not enabled(config, other):
        return
    try:
        if other == 'mpd':
            try:
                from .music_sources import mpd_command
            except ImportError:
                from music_sources import mpd_command
            status = dict(mpd_command(config, 'status'))
            if status.get('state') == 'play':
                mpd_command(config, 'pause 1')
                if dict(mpd_command(config, 'status')).get('state') == 'play':
                    raise RuntimeError('MPD did not pause')
            mark_paused('mpd')
        else:
            if not config.get('spotify', {}).get('enabled'):
                return
            try:
                from .providers import spotify
            except ImportError:
                from providers import spotify
            # This bridge addresses the local Spotifyd instance; never an
            # unrelated phone/Echo currently active on the Spotify account.
            status = spotify(config, 'pause_only')
            for _ in range(10):
                if not status.get('connected') or status.get('paused', True):
                    mark_paused('spotify')
                    return
                time.sleep(.1)
                status = spotify(config)
            raise RuntimeError('Spotify did not pause')
    except Exception:
        raise PlaybackConflict(f'{other.upper() if other == "mpd" else "Spotify"} could not be paused; {target.upper() if target == "mpd" else "Spotify"} was not started.') from None


@contextmanager
def starting(config, source, enabled=True):
    """Hold the same lock across pause-other and start-new to prevent races."""
    with lock:
        if enabled:
            pause_other(config, source)
        yield
