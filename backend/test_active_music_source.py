"""The overview follows playback rather than the last browser selection."""

import os

os.environ.setdefault('DASHBOARD_TOKEN', 'test-only-token')
os.environ.setdefault('DASHBOARD_CONTENT_CONFIG', '/tmp/tv-dashboard-test-unconfigured.json')

import pytest
from fastapi.testclient import TestClient

import app as server
import live_screen
import providers
from protocol import Panel, Screen, Theme


def player(title, paused=True, connected=True, state='ready'):
    return {'state': state, 'data': {
        'connected': connected, 'paused': paused, 'title': title,
        'artist': title + ' artist', 'image_url': '/artwork/mpd/' + title,
        'position': 25, 'duration': 100, 'volume': 34,
        'queue': [{'id': '42', 'title': 'Next MPD song', 'position': 1}],
    }}


@pytest.mark.parametrize('preferred,playing', [('spotify', 'mpd'), ('mpd', 'spotify')])
def test_overview_metadata_artwork_queue_and_transport_follow_playing_source(monkeypatch, preferred, playing):
    cache = providers.Content()
    cache.cache = {source: player(source, paused=source != playing) for source in ['mpd', 'spotify']}
    monkeypatch.setattr(live_screen, 'content', cache)
    config = {'music_source': preferred}
    document = Screen(id='home', title='Home', theme=Theme(), panels=[
        Panel(id='music', title='Music', action_id='music'),
        Panel(id='music.controls', title='Audio', action_id='music'),
    ])
    document = live_screen.LiveWidgets(config, None).apply(document)
    music = document.panel('music')
    assert music.data['title'] == playing
    assert music.data['source_label'] == ('MPD' if playing == 'mpd' else 'Spotify')
    assert music.image_url.endswith('/' + playing)
    assert music.data['playing'] is True
    assert document.panel('music.controls').data['rows'][0][1]['glyph'] == 'Ⅱ'
    assert config['music_source'] == preferred  # Browsing preference stays independent.

    # A subsequent status change (including an external controller) switches
    # the overview without needing a dashboard action or preference write.
    cache.cache[playing]['data']['paused'] = True
    cache.cache[preferred]['data']['paused'] = False
    updated = live_screen.LiveWidgets(config, None).apply(document)
    assert updated.panel('music').data['title'] == preferred


def test_fresh_playback_beats_stale_playing_metadata_and_idle_keeps_preference():
    cache = providers.Content()
    cache.cache = {'spotify': player('old', paused=False, state='stale'),
                   'mpd': player('current', paused=False)}
    assert cache.active_music_source({'music_source': 'spotify'}) == 'mpd'
    for source in cache.cache:
        cache.cache[source]['data']['paused'] = True
    for preferred in ['spotify', 'mpd']:
        assert cache.active_music_source({'music_source': preferred}) == preferred


def test_overview_control_targets_playing_mpd_but_explicit_card_still_targets_spotify(monkeypatch):
    cache = providers.Content()
    cache.cache = {'spotify': player('Spotify', connected=False),
                   'mpd': player('MPD', paused=False)}
    monkeypatch.setattr(providers, 'configuration', lambda: {'music_source': 'spotify'})
    calls = []
    monkeypatch.setattr(providers.music_sources, 'control',
                        lambda config, source, command: calls.append((source, command)) or {'paused': True})
    monkeypatch.setattr(providers, 'spotify_action',
                        lambda config, command: calls.append(('spotify', command)) or {'paused': True})
    monkeypatch.setattr(cache, 'refresh_one', lambda *args: None)
    cache.control('pause')
    cache.control('pause', source='spotify')
    assert calls == [('mpd', 'pause'), ('spotify', 'pause')]


def test_overview_music_patch_retries_until_both_player_states_are_known(monkeypatch):
    cache = providers.Content()
    cache.cache = {'spotify': player('Spotify', connected=False)}
    monkeypatch.setattr(server, 'content', cache)
    monkeypatch.setattr(server, 'configuration', lambda: {'music_source': 'spotify'})
    monkeypatch.setattr(server, 'get_screen', lambda **kwargs: Screen(id='home', title='Home', theme=Theme(), panels=[]))
    result = TestClient(server.app).get('/widgets?groups=music', headers={'Authorization': 'Bearer ' + server.TOKEN})
    assert result.status_code == 200
    assert result.json()['retry'] == ['music']
    cache.cache['mpd'] = player('MPD', paused=False)
    result = TestClient(server.app).get('/widgets?groups=music', headers={'Authorization': 'Bearer ' + server.TOKEN})
    assert result.json()['retry'] == []
