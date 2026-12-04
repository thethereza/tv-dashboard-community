"""Native Spotify page, action and API failure contracts without real playback."""

import io
import json
import time
from urllib.error import HTTPError

import pytest

from backend import music_browse, spotify_browse as browse, spotify_api
from backend.protocol import Action, Theme

ID = 'A' * 22
TRACK = {'id': ID, 'type': 'track', 'name': 'A song', 'uri': 'spotify:track:' + ID,
         'artists': [{'name': 'An artist'}], 'duration_ms': 125000}


class FakeAPI:
    generation = 1

    def __init__(self):
        self.calls = []
        self.fail_after = None

    def request(self, path, method='GET', **kwargs):
        self.calls.append((path, method, kwargs))
        if method == 'POST' and path.endswith('queue') and self.fail_after is not None:
            posts = [c for c in self.calls if c[0].endswith('queue') and c[1] == 'POST']
            if len(posts) > self.fail_after:
                raise spotify_api.SpotifyError('Rate limited')
        if path.startswith('playlists/') and not path.endswith('items'):
            return {'name': 'A playlist', 'images': [], 'items': {'total': 30}}
        if path == 'search':
            kind = kwargs['params']['type']
            return {kind + 's': {'items': [TRACK], 'total': 30, 'next': 'more'}}
        return {}

    def page(self, path, offset=0, limit=48, **params):
        self.calls.append((path, 'GET', {'offset': offset, 'limit': limit}))
        if path.endswith('/items'):
            return {'items': [{'item': TRACK}, {'item': None}, {'item': dict(TRACK, is_local=True)}], 'total': 3}
        return {'items': [], 'total': 0}

    def collect(self, path, maximum=500, **params):
        self.calls.append((path, 'COLLECT', {'maximum': maximum}))
        return [{'track': TRACK}] * min(30, maximum)

    def device(self, config):
        return 'the-configured-player'

    def invalidate(self):
        self.generation += 1


@pytest.fixture
def api(monkeypatch):
    fake = FakeAPI()
    monkeypatch.setattr(browse, 'api', fake)
    from backend import playback
    monkeypatch.setattr(playback, 'pause_other', lambda config, source: None)
    browse.operations.clear()
    browse.shuffle_starts.clear()
    return fake


def test_spotify_state_is_distinct_from_mpd_and_validated():
    current = browse.state('playlist', playlist=ID)
    assert music_browse.decode(current.screen_id()) == current
    assert music_browse.BrowseState().screen_id() == 'library:e30'
    with pytest.raises(ValueError):
        music_browse.decode(browse.state('album', album='../../token').screen_id())


def test_new_playlist_items_render_native_tracks_and_two_menu_rows(api):
    result = browse.render(browse.state('playlist', playlist=ID), Theme(), {})
    data = result.panels[0].data
    assert result.panels[0].type == 'music_library'
    assert data['view'] == 'album'
    assert len(data['tiles']) == 1
    assert data['tiles'][0]['action_id'] == 'library:play-track:' + ID
    assert [b['label'] for b in data['buttons']] == ['Home', 'Playlists', 'Liked songs', 'Albums', 'Artists', 'Search', 'Refresh']
    assert data['secondary_buttons'][2]['action_id'] == 'library:add-selection'
    assert 'Spotify' in data['search_title']


def test_search_respects_new_ten_result_api_limit(api):
    browse.fetch_page(browse.state('search', query='test'))
    calls = [call for call in api.calls if call[0] == 'search']
    assert len(calls) == 3
    assert [call[2]['params']['offset'] for call in calls] == [0, 10, 20]
    assert all(call[2]['params']['limit'] == 10 for call in calls)


def test_explicit_track_targets_local_device_without_queue_append(api):
    browse.perform(browse.state('liked'), 'library:play-track:' + ID, {})
    writes = [call for call in api.calls if call[1] != 'GET']
    assert writes[0] == ('me/player', 'PUT', {'body': {'device_ids': ['the-configured-player'], 'play': False}})
    assert next(call for call in reversed(writes) if call[0] == 'me/player/play')[2]['body'] == {'uris': ['spotify:track:' + ID]}
    assert next(call for call in reversed(writes) if call[0] == 'me/player/play')[2]['params']['device_id'] == 'the-configured-player'
    assert not any(call[0].endswith('queue') for call in writes)


def test_playlist_shuffle_uses_full_context(api):
    browse.perform(browse.state('playlist', playlist=ID), 'library:play-shuffle', {})
    assert ('me/player/shuffle', 'PUT', {'params': {'device_id': 'the-configured-player', 'state': 'true'}}) in api.calls
    assert next(call for call in reversed(api.calls) if call[0] == 'me/player/play')[2]['body']['context_uri'] == 'spotify:playlist:' + ID


def test_partial_queue_add_is_not_repeated_for_same_request(api):
    api.fail_after = 2
    action = Action(action_id='library:add-selection', request_id='append-once', screen_id=browse.state('liked').screen_id())
    first = browse.handle(action, Theme(), {})
    second = browse.handle(action, Theme(), {})
    assert 'Added 2 songs' in first.panels[0].data['message']
    assert first.panels[0].data['message'] == second.panels[0].data['message']
    assert len([call for call in api.calls if call[0].endswith('queue') and call[1] == 'POST']) == 3
    assert ('me/tracks', 'COLLECT', {'maximum': 25}) in api.calls


def test_api_failure_stays_in_native_page(api, monkeypatch):
    def unavailable(*args, **kwargs):
        raise spotify_api.SpotifyError('Sign in again')
    monkeypatch.setattr(api, 'page', unavailable)
    result = browse.render(browse.state(), Theme(), {})
    assert result.panels[0].data['message'] == 'Sign in again'
    assert result.panels[0].data['buttons']


def test_refresh_preserves_refresh_token_and_private_file(tmp_path, monkeypatch):
    path = tmp_path / 'tokens.json'
    path.write_text(json.dumps({'client_id': 'client', 'refresh_token': 'old-refresh', 'access_token': 'expired', 'expires_at': 0}))
    monkeypatch.setattr(spotify_api, 'urlopen', lambda *a, **k: io.BytesIO(json.dumps({'access_token': 'new-access', 'expires_in': 3600}).encode()))
    client = spotify_api.SpotifyAPI(path)
    assert client.token() == 'new-access'
    assert json.loads(path.read_text())['refresh_token'] == 'old-refresh'
    assert path.stat().st_mode & 0o777 == 0o600


def test_rate_limit_does_not_repeat_mutating_request(tmp_path, monkeypatch):
    client = spotify_api.SpotifyAPI(tmp_path / 'unused')
    monkeypatch.setattr(client, 'token', lambda **kwargs: 'test-token')
    calls = []
    def limited(*args, **kwargs):
        calls.append(1)
        raise HTTPError('not-logged', 429, 'limited', {'Retry-After': '30'}, None)
    monkeypatch.setattr(spotify_api, 'urlopen', limited)
    with pytest.raises(spotify_api.SpotifyError, match='30 seconds'):
        client.request('me/player/queue', 'POST')
    with pytest.raises(spotify_api.SpotifyError, match='rate limiting'):
        client.request('me/player/queue', 'POST')
    assert len(calls) == 1
    assert client.blocked_until > time.time()


def test_browse_dispatch_keeps_spotify_separate_from_mpd(api):
    action = Action(action_id='music:browse', request_id='browse-spotify', screen_id='music')
    result = music_browse.handle(action, Theme(), {'music_source': 'spotify'})
    assert music_browse.decode(result.id).source == 'spotify'
    assert result.panels[0].data['source'] == 'spotify'
    assert music_browse.decode(result.id).view == 'playlists'
    assert api.calls[0][0] == 'me/playlists'
    assert not any(call[1] in {'PUT', 'POST'} for call in api.calls)


def test_search_kind_preserves_phrase_without_long_action_ids(api):
    current = browse.state('search', query='a' * 256)
    action = Action(action_id='library:spotify-kind:album', request_id='kind', screen_id=current.screen_id())
    result = browse.handle(action, Theme(), {})
    next_state = music_browse.decode(result.id)
    assert next_state.query == current.query
    assert next_state.search_type == 'album'
    assert all(len(button['action_id']) <= 256 for button in result.panels[0].data['buttons'])


def test_configured_player_is_required_and_no_other_device_is_selected(monkeypatch):
    client = spotify_api.SpotifyAPI()
    monkeypatch.setattr(client, 'request', lambda *a, **k: {'devices': [{'id': 'other', 'name': 'Someone else', 'is_active': True}]})
    with pytest.raises(spotify_api.SpotifyError, match='unavailable'):
        client.device({'spotify': {'device_name': 'Your Spotify player'}})


def test_restricted_followed_playlist_keeps_metadata_and_context_playback(api, monkeypatch):
    def restricted(*args, **kwargs):
        raise spotify_api.SpotifyError('Denied', status=403)
    monkeypatch.setattr(api, 'page', restricted)
    result = browse.render(browse.state('playlist', playlist=ID), Theme(), {})
    data = result.panels[0].data
    assert result.title == 'A playlist'
    assert 'own or collaborate' in data['message']
    assert data['count_label'] == 'Song list restricted'
    assert data['empty_message'] == 'Use the playlist controls above'
    actions = [button['action_id'] for button in data['secondary_buttons']]
    assert 'library:play-selection' in actions
    assert 'library:open-spotify' in actions
    assert 'library:add-selection' not in actions


def test_successful_player_command_does_not_require_json_response(monkeypatch):
    client = spotify_api.SpotifyAPI()
    monkeypatch.setattr(client, 'token', lambda **kwargs: 'test-token')
    monkeypatch.setattr(spotify_api, 'urlopen', lambda *args, **kwargs: io.BytesIO(b'OK'))
    assert client.request('me/player/shuffle', 'PUT') == {}


def test_restricted_playlist_error_is_cached_until_refresh(monkeypatch):
    client = spotify_api.SpotifyAPI()
    monkeypatch.setattr(client, 'token', lambda **kwargs: 'test-token')
    calls = []
    def denied(*args, **kwargs):
        calls.append(1)
        raise HTTPError('not-logged', 403, 'denied', {}, None)
    monkeypatch.setattr(spotify_api, 'urlopen', denied)
    for _ in range(2):
        with pytest.raises(spotify_api.SpotifyError):
            client.request('playlists/' + ID + '/items')
    assert len(calls) == 1
    client.invalidate()
    with pytest.raises(spotify_api.SpotifyError):
        client.request('playlists/' + ID + '/items')
    assert len(calls) == 2


def test_repeated_context_shuffle_changes_first_song_and_keeps_full_playlist(api, monkeypatch):
    class PredictableRandom:
        def randrange(self, stop):
            return 0
    monkeypatch.setattr(browse.random, 'SystemRandom', PredictableRandom)
    current = browse.state('playlist', playlist=ID)
    positions = []
    for _ in range(2):
        browse.perform(current, 'library:play-shuffle', {})
        positions.append(next(call for call in reversed(api.calls) if call[0] == 'me/player/play')[2]['body']['offset']['position'])
        assert next(call for call in reversed(api.calls) if call[0] == 'me/player/play')[2]['body']['context_uri'] == 'spotify:playlist:' + ID
    assert positions == [1, 0]
    browse.perform(current, 'library:play-selection', {})
    assert next(call for call in reversed(api.calls) if call[0] == 'me/player/play')[2]['body']['offset']['position'] == 0


def test_liked_song_shuffle_randomizes_explicit_order_and_avoids_repeat_start(api, monkeypatch):
    rows = [{'track': dict(TRACK, id=letter * 22, uri='spotify:track:' + letter * 22)} for letter in 'ABC']
    monkeypatch.setattr(api, 'collect', lambda *args, **kwargs: rows)
    class PredictableRandom:
        def shuffle(self, values):
            values.reverse()
    monkeypatch.setattr(browse.random, 'SystemRandom', PredictableRandom)
    starts = []
    for _ in range(2):
        browse.perform(browse.state('liked'), 'library:play-shuffle', {})
        uris = next(call for call in reversed(api.calls) if call[0] == 'me/player/play')[2]['body']['uris']
        assert set(uris) == {row['track']['uri'] for row in rows}
        starts.append(uris[0])
    assert starts == ['spotify:track:' + 'C' * 22, 'spotify:track:' + 'B' * 22]
