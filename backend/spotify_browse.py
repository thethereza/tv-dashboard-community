"""Python-authored Spotify pages using the same native renderer as the MPD catalog."""

from collections import OrderedDict
from datetime import datetime
import re
import random
import threading
from zoneinfo import ZoneInfo

try:
    from .music_browse import BrowseState, LibraryContent, LibraryTile, decode, goto
    from .protocol import Panel, Screen
    from .spotify_api import api, SpotifyError
except ImportError:
    from music_browse import BrowseState, LibraryContent, LibraryTile, decode, goto
    from protocol import Panel, Screen
    from spotify_api import api, SpotifyError

PAGE = 48
# Spotify accepts at most 100 explicit URIs per playback start. Appending needs
# one HTTP call per song, so keep a remote interaction bounded to 25 additions.
PLAY_LIMIT = 100
ADD_LIMIT = 25
operations = OrderedDict()
operation_lock = threading.RLock()
shuffle_starts = OrderedDict()


def shuffle_position(context, count):
    """Pick a fresh start while keeping retries idempotent in handle()."""
    previous = shuffle_starts.get(context, 0)
    if count <= 1:
        return 0
    position = random.SystemRandom().randrange(count - 1)
    if position >= previous:
        position += 1
    shuffle_starts[context] = position
    while len(shuffle_starts) > 128:
        shuffle_starts.popitem(last=False)
    return position


def context_count(current):
    """Use collection metadata, including followed playlists with hidden songs."""
    kind = current.view
    key = current.album if kind == 'album' else current.playlist
    try:
        metadata = api.request(f'{kind}s/{key}')
        if kind == 'album':
            return metadata.get('total_tracks', 0)
        count = (metadata.get('items') or metadata.get('tracks') or {}).get('total')
        if count is not None:
            return count
        for playlist in api.collect('me/playlists', maximum=500):
            if playlist.get('id') == key:
                return (playlist.get('items') or playlist.get('tracks') or {}).get('total', 0)
    except SpotifyError:
        pass  # A hidden count must not prevent whole-context playback.
    return 0


class SpotifyContent(LibraryContent):
    source: str = 'spotify'
    search_title: str = 'Search Spotify · Speak or type'
    track_hint: str = 'Select a song to play it on Spotify'
    open_action: str = 'library:open-spotify'
    count_label: str = ''
    empty_message: str = ''


def state(view='playlists', **values):
    return BrowseState(source='spotify', view=view, **values)


def cover(item):
    images = item.get('images') or (item.get('album') or {}).get('images') or []
    # Pick a small supplied image without modifying Spotify artwork.
    return min(images, key=lambda x: abs((x.get('width') or 320) - 320)).get('url', '') if images else ''


def artists(item):
    return ', '.join(a.get('name', '') for a in item.get('artists', []))


def playable(item):
    return (isinstance(item, dict) and item.get('type', 'track') == 'track'
            and not item.get('is_local') and item.get('is_playable') is not False
            and bool(re.fullmatch(r'spotify:track:[A-Za-z0-9]{22}', item.get('uri', ''))))


def track(row):
    """The 2026 playlist API calls its nested object item; saved tracks use track."""
    return row.get('item') or row.get('track') or row


def tile(item, kind, index=0, image=''):
    key = item.get('id', '')
    if not re.fullmatch('[A-Za-z0-9]{22}', key):
        return None
    if kind == 'track':
        if not playable(item):
            return None
        seconds = item.get('duration_ms', 0) // 1000
        subtitle = f'{artists(item)} · {seconds // 60}:{seconds % 60:02d}'
        action = 'library:play-track:' + key
    elif kind == 'artist':
        subtitle = 'Artist · Albums'
        action = goto(state('albums', artist=key))
    elif kind == 'playlist':
        count = (item.get('items') or item.get('tracks') or {}).get('total')
        subtitle = f'{count} songs' if count is not None else 'Playlist'
        action = goto(state('playlist', playlist=key))
    else:
        subtitle = artists(item) or item.get('release_date', '')[:4]
        action = goto(state('album', album=key))
    return LibraryTile(id=f'{kind}-{key}-{index}', title=item.get('name') or 'Untitled',
                       subtitle=subtitle, image_url=cover(item) or image,
                       action_id=action, kind=kind)


def library_artists():
    """Derive an A–Z index from saved albums without requesting extra OAuth scopes."""
    found = {}
    for row in api.collect('me/albums', maximum=500):
        album = row.get('album') or {}
        for artist in album.get('artists', []):
            if artist.get('id'):
                found.setdefault(artist['id'], dict(artist, images=album.get('images', [])))
    return sorted(found.values(), key=lambda a: a.get('name', '').casefold())


def fetch_page(current):
    """Return page items, total, next-page presence, and optional collection metadata."""
    offset = current.offset
    metadata = {}
    if current.view == 'playlists':
        page = api.page('me/playlists', offset, PAGE)
        kind = 'playlist'
    elif current.view == 'liked':
        page = api.page('me/tracks', offset, PAGE)
        kind = 'track'
    elif current.view == 'albums':
        page = api.page(f'artists/{current.artist}/albums' if current.artist else 'me/albums', offset, PAGE)
        kind = 'album'
    elif current.view == 'album':
        metadata = api.request('albums/' + current.album)
        page = api.page(f'albums/{current.album}/tracks', offset, PAGE)
        kind = 'track'
    elif current.view == 'playlist':
        metadata = api.request('playlists/' + current.playlist)
        try:
            page = api.page(f'playlists/{current.playlist}/items', offset, PAGE)
        except SpotifyError as error:
            if error.status != 403:
                raise
            metadata['access_note'] = ('Spotify restricts song lists to playlists you own or collaborate on. '
                                       'Use Play sequentially, Shuffle play, or Open in Spotify for this playlist.')
            total = (metadata.get('items') or metadata.get('tracks') or {}).get('total', 0)
            return [], 'track', total, False, metadata
        kind = 'track'
    elif current.view == 'artists':
        entries = library_artists()
        return entries[offset:offset + PAGE], 'artist', len(entries), offset + PAGE < len(entries), {}
    elif current.view == 'search':
        if not current.query:
            return [], current.search_type, 0, False, {}
        # New development apps allow 10 results per search request. Gather a
        # 30-item page in three calls to fill the 8x3 grid without breaking limits.
        items = []
        total = 0
        has_next = False
        for start in range(offset, offset + 30, 10):
            result = api.request('search', params=dict(q=current.query, type=current.search_type, offset=start, limit=10))
            page = result.get(current.search_type + 's') or {}
            items.extend(page.get('items') or [])
            total = page.get('total', 0)
            has_next = bool(page.get('next'))
            if not has_next:
                break
        return items, current.search_type, total, has_next, {}
    else:
        return [], 'navigation', 0, False, {}
    entries = page.get('items') or []
    if kind == 'track':
        entries = [track(row) for row in entries if row]
    elif current.view == 'albums' and not current.artist:
        entries = [row.get('album') or {} for row in entries if row]
    return entries, kind, page.get('total', len(entries)), bool(page.get('next')), metadata


def render(current, theme, config, message=''):
    data = SpotifyContent(source='spotify', search_title='Search Spotify · Speak or type',
                          track_hint='Select a song to play it on Spotify',
                          view='album' if current.view in {'album', 'playlist', 'liked'} else current.view,
                          offset=current.offset, page_size=PAGE, query=current.query, message=message,
                          generation=str(api.generation))
    data.buttons = [{'label': label, 'action_id': goto(state(view))} for view, label in [
        ('playlists', 'Playlists'), ('liked', 'Liked songs'), ('albums', 'Albums'),
        ('artists', 'Artists'), ('search', 'Search'),
    ]]
    data.buttons.insert(0, {'label': 'Home', 'action_id': 'library:home'})
    data.buttons.append({'label': 'Refresh', 'action_id': 'library:refresh'})
    data.secondary_buttons = []
    if current.view == 'search':
        data.secondary_buttons = [{'label': 'Search phrase', 'action_id': 'library:input'}] + [
            {'label': label, 'action_id': 'library:spotify-kind:' + kind}
            for kind, label in [('track', 'Songs'), ('album', 'Albums'), ('artist', 'Artists'), ('playlist', 'Playlists')]]
    if current.view in {'album', 'playlist', 'liked'} or (current.view == 'search' and current.search_type == 'track' and current.query):
        data.secondary_buttons.extend([
            {'label': 'Play sequentially', 'action_id': 'library:play-selection'},
            {'label': 'Shuffle play', 'action_id': 'library:play-shuffle'},
            {'label': 'Add up to 25', 'action_id': 'library:add-selection'},
            {'label': 'Open in Spotify', 'action_id': 'library:open-spotify'},
        ])
    elif current.view != 'search':
        data.secondary_buttons = [{'label': 'Now playing', 'action_id': 'music'},
                                  {'label': 'Open in Spotify', 'action_id': 'library:open-spotify'}]
    title = {'playlists': 'Your playlists', 'liked': 'Liked songs', 'albums': 'Albums',
             'artists': 'Your artists', 'search': 'Search Spotify'}.get(current.view, 'Spotify')
    try:
        items, kind, total, more, metadata = fetch_page(current)
        data.tiles = [value for i, item in enumerate(items) if item and (value := tile(item, kind, current.offset + i, cover(metadata)))]
        data.total = total
        if metadata:
            title = metadata.get('name') or title
            data.art_url = cover(metadata)
            data.description = f'{artists(metadata)} · {total} songs' if current.view == 'album' else f'{total} songs · Spotify playlist'
            if metadata.get('access_note'):
                data.message = (message + ' · ' if message else '') + metadata['access_note']
                data.description = 'Spotify playlist · Song list restricted'
                data.count_label = 'Song list restricted'
                data.empty_message = 'Use the playlist controls above'
                data.track_hint = 'Whole-playlist playback is available'
                data.secondary_buttons = [button for button in data.secondary_buttons if button['action_id'] != 'library:add-selection']
        elif current.view == 'liked':
            data.description = f'{total} liked songs · Play selection uses up to {PLAY_LIMIT}'
            data.art_url = next((entry.image_url for entry in data.tiles if entry.image_url), '')
        elif current.view == 'artists':
            data.description = 'Artists from your saved albums · A–Z'
            all_artists = library_artists()
            for i, artist in enumerate(all_artists):
                letter = artist.get('name', '#')[:1].upper()
                letter = letter if re.fullmatch('[A-Z]', letter) else '#'
                if not any(row['letter'] == letter for row in data.alphabet):
                    data.alphabet.append(dict(letter=letter, offset=i, action_id='library:letter:' + letter))
        elif current.view == 'search':
            data.description = f'“{current.query}” · {current.search_type.title()} results' if current.query else 'Search Spotify using the voice keyboard or type a phrase'
        if more:
            step = 30 if current.view == 'search' else PAGE
            data.next_screen = current.model_copy(update={'offset': current.offset + step}).screen_id()
        if current.offset:
            data.previous_action = 'library:previous'
        data.now_playing = 'Spotify · ' + config.get('spotify', {}).get('device_name', 'Your Spotify player')
        try:
            if __package__:
                from .providers import content
            else:
                from providers import content
            music = content.get('spotify')['data']
            if music.get('title'):
                data.now_playing = music['title'] + ' — ' + music.get('artist', '')
        except (KeyError, TypeError):
            pass
    except SpotifyError as error:
        data.message = (message + ' · ' if message else '') + str(error)
    return Screen(id=current.screen_id(), title=title, subtitle='Spotify · Your music',
                  badge='SPOTIFY', clock=datetime.now(ZoneInfo(config.get('timezone', 'UTC'))).strftime('%I:%M').lstrip('0'),
                  theme=theme, columns=1, detail=True, background=config.get('background', 'solid'),
                  panels=[Panel(id='library', title=title, type='music_library', action_id='library', data=data)])


def selection(current, maximum):
    """Resolve a bounded set in collection order, independent of the scrolled page."""
    if current.view == 'album':
        rows = api.collect(f'albums/{current.album}/tracks', maximum=maximum)
    elif current.view == 'playlist':
        rows = api.collect(f'playlists/{current.playlist}/items', maximum=maximum)
    elif current.view == 'liked':
        rows = api.collect('me/tracks', maximum=maximum)
    elif current.view == 'search' and current.search_type == 'track' and current.query:
        rows = []
        for offset in range(0, maximum, 10):
            result = api.request('search', params=dict(q=current.query, type='track', offset=offset, limit=min(10, maximum - offset)))
            page = result.get('tracks') or {}
            rows.extend(page.get('items') or [])
            if not page.get('next'):
                break
    else:
        raise ValueError('Open an album, playlist, liked songs or song search first')
    return [item['uri'] for row in rows if row and playable(item := track(row))][:maximum]


def perform(current, name, config):
    try:
        from . import playback
    except ImportError:
        import playback
    with playback.lock:
        device = api.device(config)
        playing = False
        if name in {'library:pause', 'library:skip', 'library:previous'}:
            status = api.request('me/player', ttl=0)
            playing = bool(status.get('is_playing') and (status.get('device') or {}).get('id') == device)
        starts = (name.startswith('library:play-') or name in {'library:skip', 'library:previous'}
                  or (name == 'library:pause' and not playing))
        with playback.starting(config, 'spotify', enabled=starts):
            return perform_on_device(current, name, config, device, playing)


def perform_on_device(current, name, config, device, playing=False):
    params = {'device_id': device}
    advance_shuffled = False
    if name in {'library:pause', 'library:skip', 'library:previous'}:
        if name != 'library:pause':
            api.request('me/player/next' if name.endswith('skip') else 'me/player/previous', 'POST', params=params)
        else:
            if not playing:
                api.request('me/player', 'PUT', body={'device_ids': [device], 'play': False})
            api.request('me/player/pause' if playing else 'me/player/play', 'PUT', params=params)
        return 'Spotify player updated'
    if name.startswith('library:play-track:'):
        key = name.removeprefix('library:play-track:')
        if not re.fullmatch('[A-Za-z0-9]{22}', key):
            raise ValueError('Invalid Spotify track')
        body = {'uris': ['spotify:track:' + key]}
        shuffled = False
    elif name in {'library:play-selection', 'library:play-shuffle'}:
        shuffled = name.endswith('shuffle')
        if current.view in {'album', 'playlist'}:
            key = current.album if current.view == 'album' else current.playlist
            body = {'context_uri': f'spotify:{current.view}:{key}', 'offset': {'position': 0}}
            if shuffled:
                count = context_count(current)
                if count:
                    body['offset']['position'] = shuffle_position(body['context_uri'], count)
                else:
                    # Spotify may hide a followed playlist's count as well as
                    # its songs. Advance into its shuffled context in that case.
                    body.pop('offset')
                    advance_shuffled = True
            else:
                shuffle_starts[body['context_uri']] = 0
        else:
            uris = selection(current, PLAY_LIMIT)
            if not uris:
                raise ValueError('No playable songs found')
            body = {'uris': uris}
            if shuffled:
                random.SystemRandom().shuffle(uris)
                context = current.model_copy(update={'offset': 0}).screen_id()
                previous = shuffle_starts.get(context)
                if len(uris) > 1 and uris[0] == previous:
                    uris[0], uris[1] = uris[1], uris[0]
                shuffle_starts[context] = uris[0]
                while len(shuffle_starts) > 128:
                    shuffle_starts.popitem(last=False)
    elif name == 'library:add-selection':
        uris = selection(current, ADD_LIMIT)
        if not uris:
            raise ValueError('No playable songs found')
        added = 0
        try:
            for uri in uris:
                api.request('me/player/queue', 'POST', params=dict(params, uri=uri))
                added += 1
        except SpotifyError as error:
            # Do not automatically replay a partially appended batch.
            return f'Added {added} songs; stopped: {error}'
        return f'Added {added} songs to Spotify queue'
    else:
        raise ValueError('Unknown Spotify playback action')
    # An available Connect device may be inactive. Activate this player before
    # issuing commands; otherwise Spotify rejects shuffle with "no active device".
    api.request('me/player', 'PUT', body={'device_ids': [device], 'play': False})
    # Set the requested playback mode explicitly; do not inherit shuffle from
    # another Spotify app. Only the configured local player is targeted.
    api.request('me/player/play', 'PUT', params=params, body=body)
    # Starting a new context can reset Spotifyd's shuffle setting, so apply it
    # to the newly started context rather than to the previous one.
    api.request('me/player/shuffle', 'PUT', params=dict(params, state=str(shuffled).lower()))
    if advance_shuffled:
        api.request('me/player/next', 'POST', params=params)
    return 'Playing on Spotify' + (' · Shuffle on' if shuffled else '')


def handle(action, theme, config):
    current = decode(action.screen_id) if action.screen_id.startswith('library:') else state()
    name = action.action_id
    message = ''
    if name == 'library:home':
        if __package__:
            from .app import screen
        else:
            from app import screen
        return screen()
    if name in {'library:play-selection', 'library:play-shuffle', 'library:add-selection', 'library:pause', 'library:skip'} or name.startswith('library:play-track:'):
        with operation_lock:
            if action.request_id in operations:
                message = operations[action.request_id]
            else:
                try:
                    message = perform(current, name, config)
                except SpotifyError as error:
                    message = str(error)
                operations[action.request_id] = message
                while len(operations) > 256:
                    operations.popitem(last=False)
    elif name == 'music:browse':
        current = state()
    elif name == 'library:return':
        current = decode(action.value)
    elif name == 'back':
        if current.view == 'playlists':
            return None
        current = state()
    elif name == 'library:refresh':
        api.invalidate()
        message = 'Spotify library refreshed'
    elif name == 'library:input':
        if not isinstance(action.value, str) or not 0 < len(action.value.strip()) <= 256:
            raise ValueError('Enter a search phrase (up to 256 characters)')
        current = state('search', query=action.value.strip(), search_type=current.search_type)
    elif name.startswith('library:spotify-kind:'):
        kind = name.rsplit(':', 1)[1]
        if kind not in {'track', 'album', 'artist', 'playlist'}:
            raise ValueError('Invalid Spotify search category')
        current = state('search', query=current.query, search_type=kind)
    elif name in {'library:next', 'library:previous'}:
        step = 30 if current.view == 'search' else PAGE
        current = current.model_copy(update={'offset': max(0, current.offset + (step if name.endswith('next') else -step))})
    elif name.startswith('library:letter:'):
        letter = name.rsplit(':', 1)[1]
        if current.view != 'artists' or not re.fullmatch('[A-Z#]', letter):
            raise ValueError('Invalid artist letter')
        index = next((i for i, artist in enumerate(library_artists()) if
                      (artist.get('name', '#')[:1].upper() if artist.get('name', '#')[:1].upper() in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' else '#') == letter), None)
        if index is None:
            raise ValueError('No artists for that letter')
        current = current.model_copy(update={'offset': index})
    elif name == 'library:open-spotify':
        result = render(current, theme, config)
        suffix = 'album/' + current.album if current.album else 'playlist/' + current.playlist if current.playlist else 'artist/' + current.artist if current.artist else 'collection/tracks' if current.view == 'liked' else ''
        result.open_url = 'https://open.spotify.com/' + suffix
        return result
    elif name.startswith('library:'):
        current = decode(name)
    else:
        raise ValueError('Unknown Spotify action')
    return render(current, theme, config, message)
