"""Spotify Web API transport, private PKCE token refresh, and bounded read caching."""

from collections import OrderedDict
import copy
import json
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    from tools.authorize_spotify import save_private
except ImportError:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools.authorize_spotify import save_private


class SpotifyError(Exception):
    """A public error with no tokens, personal API bodies, or private URLs."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class SpotifyAPI:
    def __init__(self, token_path=None):
        self.token_path = token_path or Path(__file__).resolve().parents[1] / '.runtime/spotify-tokens.json'
        self.lock = threading.RLock()
        self.cache = OrderedDict()
        self.blocked_until = 0
        self.generation = 0

    def token(self, force=False):
        """Serialize refreshes so rotating refresh tokens cannot overwrite one another."""
        with self.lock:
            try:
                tokens = json.loads(self.token_path.read_text())
                if not force and tokens['expires_at'] > time.time() + 60:
                    return tokens['access_token']
                body = urlencode(dict(grant_type='refresh_token',
                                      refresh_token=tokens['refresh_token'],
                                      client_id=tokens['client_id'])).encode()
                request = Request('https://accounts.spotify.com/api/token', data=body,
                                  headers={'Content-Type': 'application/x-www-form-urlencoded'})
                with urlopen(request, timeout=12) as response:
                    refreshed = json.load(response)
                tokens.update(refreshed)
                tokens['expires_at'] = time.time() + refreshed['expires_in']
                save_private(self.token_path, tokens)
                return tokens['access_token']
            except (OSError, ValueError, KeyError, URLError):
                raise SpotifyError('Spotify sign-in expired or unavailable. Reconnect using the authorization tool.') from None

    def request(self, path, method='GET', params=None, body=None, ttl=120):
        if not path or path.startswith('/') or '..' in path or '://' in path:
            raise ValueError('Invalid Spotify endpoint')
        key = path + ('?' + urlencode(params) if params else '')
        now = time.time()
        with self.lock:
            cached = self.cache.get(key) if method == 'GET' else None
            if cached and cached[0] > now:
                if isinstance(cached[1], SpotifyError):
                    raise SpotifyError(str(cached[1]), status=cached[1].status)
                return copy.deepcopy(cached[1])
            if self.blocked_until > now:
                raise SpotifyError('Spotify is rate limiting requests. Please wait before refreshing.')
        for attempt in range(2):
            token = self.token(force=attempt == 1)
            request = Request('https://api.spotify.com/v1/' + key,
                              data=json.dumps(body).encode() if body is not None else None,
                              method=method, headers={'Authorization': 'Bearer ' + token,
                                                     'Content-Type': 'application/json'})
            try:
                with urlopen(request, timeout=12) as response:
                    # Player commands may return 200 with a non-JSON body.
                    # A successful status is the acknowledgement; only GETs
                    # have JSON data that this client needs to decode.
                    raw = response.read() if method == 'GET' else b''
                    value = json.loads(raw) if raw else {}
                if method == 'GET' and ttl:
                    with self.lock:
                        self.cache[key] = (time.time() + ttl, value)
                        while len(self.cache) > 256:
                            self.cache.popitem(last=False)
                return copy.deepcopy(value)
            except HTTPError as error:
                if error.code == 401 and attempt == 0:
                    continue  # A rejected token is safe to refresh and retry once.
                if error.code == 429:
                    try:
                        wait = min(3600, max(1, int(error.headers.get('Retry-After', '60'))))
                    except ValueError:
                        wait = 60
                    with self.lock:
                        self.blocked_until = time.time() + wait
                    raise SpotifyError(f'Spotify request limit reached. Try again in {wait} seconds.') from None
                messages = {403: 'Spotify denied access. Check Premium, app access and playlist ownership.',
                            404: 'Spotify item or player unavailable. Open Spotify and select Your Spotify player.'}
                failure = SpotifyError(messages.get(error.code, f'Spotify request failed (HTTP {error.code}).'), status=error.code)
                if method == 'GET' and error.code in {403, 404} and ttl:
                    with self.lock:
                        self.cache[key] = (time.time() + ttl, failure)
                        while len(self.cache) > 256:
                            self.cache.popitem(last=False)
                raise failure from None
            except (OSError, ValueError, URLError):
                raise SpotifyError('Spotify could not be reached. Try again shortly.') from None
        raise SpotifyError('Reconnect your Spotify account.')

    def invalidate(self):
        with self.lock:
            self.cache.clear()
            self.generation += 1

    def page(self, path, offset=0, limit=48, **params):
        return self.request(path, params=dict(params, offset=offset, limit=limit))

    def collect(self, path, maximum=500, **params):
        """Bound pagination and never follow server-provided URLs with credentials."""
        items = []
        while len(items) < maximum:
            page = self.page(path, len(items), min(50, maximum - len(items)), **params)
            batch = page.get('items', [])
            items.extend(batch)
            if not batch or not page.get('next'):
                break
        return items

    def device(self, config):
        devices = self.request('me/player/devices', ttl=2).get('devices', [])
        settings = config.get('spotify', {})
        wanted = settings.get('device_name', 'Your Spotify player')
        device_id = settings.get('device_id')
        match = next((d for d in devices if (d.get('id') == device_id if device_id else d.get('name') == wanted)
                      and not d.get('is_restricted') and d.get('id')), None)
        if not match:
            raise SpotifyError(f'Spotify player {wanted} is unavailable. Open it in Spotify Connect first.')
        return match['id']


api = SpotifyAPI()
