"""Playback handoffs are explicit, fail closed, and serialize competing starts."""

from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest

import playback
import music_sources


@pytest.mark.parametrize('config', [{'mpd': {'enabled': True}}, {'mpd': {'enabled': True, 'port': 6600}}])
def test_spotify_start_pauses_playing_mpd_and_never_clears_queue(monkeypatch, config):
    commands = []
    state = {'value': 'play'}
    def mpd(config, command):
        commands.append(command)
        if command == 'pause 1':
            state['value'] = 'pause'
        return [('state', state['value'])]
    monkeypatch.setattr(music_sources, 'mpd_command', mpd)
    with playback.starting(config, 'spotify'):
        assert state['value'] == 'pause'
    assert commands == ['status', 'pause 1', 'status']
    commands.clear()
    with playback.starting(config, 'spotify'):
        pass
    assert commands == ['status']


def test_mpd_handoff_uses_pause_not_a_toggle(monkeypatch):
    import providers
    calls = []
    def spotify(config, command='status'):
        calls.append(command)
        return {'connected': True, 'paused': True}
    monkeypatch.setattr(providers, 'spotify', spotify)
    for _ in range(2):
        with playback.starting({'spotify': {'enabled': True}}, 'mpd'):
            pass
    assert calls == ['pause_only', 'pause_only']


def test_failed_pause_prevents_starting_new_source(monkeypatch):
    def unavailable(*args):
        raise OSError('private transport detail')
    monkeypatch.setattr(music_sources, 'mpd_command', unavailable)
    started = []
    with pytest.raises(playback.PlaybackConflict, match='MPD could not be paused'):
        with playback.starting({'mpd': {'enabled': True, 'host': 'example'}}, 'spotify'):
            started.append(True)
    assert started == []


def test_simultaneous_start_requests_cannot_leave_both_playing(monkeypatch):
    playing = {'mpd': False, 'spotify': True}
    snapshots = []
    barrier = threading.Barrier(2)
    def pause_other(config, source):
        playing['spotify' if source == 'mpd' else 'mpd'] = False
    monkeypatch.setattr(playback, 'pause_other', pause_other)
    def start(source):
        barrier.wait()
        with playback.starting({}, source):
            time.sleep(.01)
            playing[source] = True
            snapshots.append(dict(playing))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(start, source) for source in playing]
        for future in futures:
            future.result(timeout=2)
    assert all(sum(snapshot.values()) == 1 for snapshot in snapshots)
    assert sum(playing.values()) == 1


def test_mpd_pause_does_not_stop_other_source_but_resume_does(monkeypatch):
    pauses = []
    commands = []
    current = {'state': 'play'}
    def command(config, request):
        commands.append(request)
        return [('state', current['state'])]
    monkeypatch.setattr(music_sources, 'mpd_command', command)
    monkeypatch.setattr(music_sources, 'mpd', lambda config: {'paused': True})
    monkeypatch.setattr(playback, 'pause_other', lambda config, source: pauses.append(source))
    music_sources.control({}, 'mpd', 'pause')
    assert pauses == []
    assert commands[-1] == 'pause 1'
    current['state'] = 'pause'
    music_sources.control({}, 'mpd', 'pause')
    assert pauses == ['mpd']
    assert commands[-1] == 'pause 0'


def test_confirmed_pause_freezes_cached_other_player(monkeypatch):
    import providers
    cache = providers.Content()
    cache.cache['mpd'] = {'state': 'ready', 'data': {'paused': False, 'title': 'Keep this song'}}
    cache.mark_paused('mpd')
    assert cache.get('mpd')['data'] == {'paused': True, 'title': 'Keep this song'}
