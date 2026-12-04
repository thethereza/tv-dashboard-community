"""Local capture and renewable display leases for the TV receiver."""
import base64
from contextlib import closing
import io
import json
import logging
import re
from pathlib import Path
import signal
import subprocess
import threading
import time
from uuid import uuid4
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, build_opener, ProxyHandler
import xml.etree.ElementTree as ET

from PIL import Image
import websocket
from .detection import PixelDetector

LOG = logging.getLogger('tv-ad-overlay')
HTTP = build_opener(ProxyHandler({}))
NEWS_STACK_PREFIX = 'news-stack-v1:'


class State:
    def __init__(self, app_gate=None):
        self.lock = threading.Lock()
        self.value = 'unknown'
        self.presentation = 'panel'
        self.observed = None
        self.connected = False
        self.test_until = 0
        self.output = False
        self.output_error = None
        self.app_gate = app_gate
        self.foreground_app = None
        self.app_observed = None
        self.app_error = None

    def observe_app(self, package, now, error=None):
        with self.lock:
            self.foreground_app, self.app_observed, self.app_error = package, now, error

    def sample(self, value, now, connected=True, presentation='panel'):
        with self.lock:
            self.value, self.observed, self.connected = value, now, connected
            self.presentation = presentation

    def test(self, duration, now=None):
        if type(duration) is not int or not 0 <= duration <= 30:
            raise ValueError('duration must be 0 to 30 seconds')
        with self.lock:
            self.test_until = (time.monotonic() if now is None else now) + duration

    def snapshot(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            age = now - self.observed if self.observed is not None else None
            app_age = now - self.app_observed if self.app_observed is not None else None
            allowed = self.app_gate is None or (
                self.foreground_app in self.app_gate['packages'] and
                app_age is not None and app_age < 3 and self.app_error is None)
            return {'detection': self.value, 'connected': self.connected,
                    'presentation': self.presentation,
                    'frame_age_seconds': age,
                    'active': now < self.test_until or (allowed and self.value == 'ad' and age is not None and age < 2),
                    'foreground_app': self.foreground_app, 'app_age_seconds': app_age,
                    'app_gate_allowed': allowed, 'app_error': self.app_error,
                    'test_remaining_seconds': max(0, self.test_until-now),
                    'output_active': self.output, 'output_error': self.output_error}


def foreground_package(text):
    # Only the resumed activity counts, never historical tasks or running processes.
    packages = set(re.findall(r'(?:mResumedActivity|topResumedActivity)\s*[:=]\s*ActivityRecord\{[^\n}]*\bu\d+\s+([\w.]+)/', text))
    return next(iter(packages)) if len(packages) == 1 else None


def monitor_app(config, state, stop):
    gate = config['app_gate']
    adb, serial = gate.get('adb', '/usr/bin/adb'), gate['serial']
    reconnect_at = 0
    while not stop.is_set():
        try:
            result = subprocess.run([adb, '-s', serial, 'shell', 'dumpsys', 'activity', 'activities'],
                                    capture_output=True, text=True, timeout=2, check=True)
            package = foreground_package(result.stdout)
            state.observe_app(package, time.monotonic(), None if package else 'NoUniqueResumedActivity')
        except (OSError, subprocess.SubprocessError) as error:
            state.observe_app(None, time.monotonic(), type(error).__name__)
            if time.monotonic() >= reconnect_at:
                try:
                    subprocess.run([adb, 'connect', serial], capture_output=True, timeout=3)
                except (OSError, subprocess.SubprocessError):
                    pass
                reconnect_at = time.monotonic() + 30
        stop.wait(1)


class Headlines:
    def __init__(self, feeds, cache):
        self.feeds, self.cache = feeds, Path(cache)
        self.lock = threading.Lock()
        self.items = []
        try:
            items = json.loads(self.cache.read_text())
            if isinstance(items, list):
                self.items = [self.normalize(x) for x in items[:40] if isinstance(x, (str, dict))]
        except (OSError, ValueError):
            pass

    @staticmethod
    def normalize(item):
        if isinstance(item, str):
            item = {'title': item}
        return {'title': str(item.get('title', ''))[:180],
                'summary': str(item.get('summary', ''))[:600]}

    @staticmethod
    def parse(body):
        from html import unescape
        from html.parser import HTMLParser
        class PlainText(HTMLParser):
            def __init__(self):
                super().__init__(); self.parts = []
            def handle_data(self, data):
                self.parts.append(data)
        def clean(value):
            parser = PlainText(); parser.feed(value)
            return ' '.join(unescape(' '.join(parser.parts)).split())
        root = ET.fromstring(body)
        items, seen = [], set()
        atom = '{http://www.w3.org/2005/Atom}'
        for entry in list(root.findall('.//item')) + list(root.findall('.//'+atom+'entry')):
            def field(*names):
                for name in names:
                    node = entry.find(name)
                    if node is not None:
                        value = clean(' '.join(node.itertext()))
                        if value:
                            return value
                return ''
            title = field('title', atom+'title')[:180]
            summary = field('description', atom+'summary', atom+'content',
                            '{http://purl.org/rss/1.0/modules/content/}encoded')
            # Guardian descriptions often append navigation/link text.
            summary = summary.split('Continue reading')[0].strip()[:600]
            if title and title not in seen:
                seen.add(title)
                items.append({'title': title, 'summary': summary})
        return items

    def refresh(self):
        batches = []
        for url in self.feeds:
            if urlparse(url).scheme not in {'http', 'https'}:
                continue
            try:
                req = Request(url, headers={'User-Agent': 'TV-Ad-Overlay/1.0'})
                with HTTP.open(req, timeout=5) as response:
                    body = response.read(1_000_001)
                if len(body) > 1_000_000:
                    raise ValueError('Feed too large')
                batches.append(self.parse(body)[:20])
            except Exception as error:
                LOG.warning('News refresh failed: %s', type(error).__name__)
        items, seen = [], set()
        # Interleave sources so one feed cannot monopolize the rotation.
        for index in range(max(map(len, batches), default=0)):
            for batch in batches:
                if index < len(batch) and batch[index]['title'] not in seen:
                    items.append(batch[index]); seen.add(batch[index]['title'])
        if items:
            with self.lock:
                self.items = items
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.cache.with_suffix('.tmp')
            temporary.write_text(json.dumps(items))
            temporary.replace(self.cache)

    def message(self):
        with self.lock:
            return '\n\n'.join(x['title'] for x in self.items[:3]) or 'Take a breath. Your programme returns shortly.'

    def run(self, stop):
        while not stop.is_set():
            try:
                self.refresh()
            except Exception:
                LOG.exception('News cache update failed')
            stop.wait(3600)


class NewsRotation:
    """Keep a fixed feed order per break and commit the lead after delivery."""
    def __init__(self, headlines):
        self.headlines = headlines
        self.path = headlines.cache.with_name('news-position.json')
        self.last_title = None
        self.last_order = []
        try:
            saved = json.loads(self.path.read_text())
            self.last_title = saved.get('last_title')
            if isinstance(saved.get('order'), list):
                self.last_order = [title for title in saved['order'] if isinstance(title, str)]
        except (OSError, ValueError, AttributeError):
            pass
        self.items = []
        self.break_id = ''
        self.index = 0
        self.sequence = 0
        self.until = 0
        self.pending = False

    def begin(self):
        with self.headlines.lock:
            self.items = [dict(item) for item in self.headlines.items if item['title']]
        titles = [item['title'] for item in self.items]
        self.index = 0
        if self.last_title in titles:
            self.index = (titles.index(self.last_title) + 1) % len(titles)
        elif self.last_title in self.last_order:
            after = self.last_order.index(self.last_title) + 1
            ordered = self.last_order[after:] + self.last_order[:after]
            self.index = next((titles.index(title) for title in ordered if title in titles), 0)
        self.break_id = uuid4().hex
        self.sequence = 0
        self.pending = True

    def frame(self, now):
        if not self.pending and now >= self.until and len(self.items) > 1:
            self.index = (self.index + 1) % len(self.items)
            self.sequence += 1
            self.pending = True
        stories = [self.items[(self.index + offset) % len(self.items)]
                   for offset in range(min(6, len(self.items)))]
        if not stories:
            stories = [{'title': 'While you wait', 'summary': self.headlines.message()}]
        return {'break': self.break_id, 'sequence': self.sequence, 'stories': stories}

    def accepted(self, now):
        if not self.pending:
            return
        self.pending = False
        if not self.items:
            return
        current = self.items[self.index]
        self.last_title = current['title']
        self.last_order = [item['title'] for item in self.items]
        # About 180 words/minute plus time to settle; keep brief stories legible.
        words = len((current['title']+' '+current['summary']).split())
        self.until = now + max(18, min(50, 5 + words/3))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'last_title': self.last_title, 'order': self.last_order}))
            temporary.replace(self.path)
        except OSError:
            LOG.warning('Could not persist news rotation position')


def capture_token(path):
    value = Path(path).read_text().strip()
    if not value or any(char.isspace() for char in value):
        raise ValueError('Invalid HyperHDR token file')
    return value


def decode_image(raw):
    if isinstance(raw, bytes):
        data = raw
    else:
        event = json.loads(raw)
        if event.get('success') is False:
            raise RuntimeError('HyperHDR stream rejected')
        if event.get('command') != 'ledcolors-imagestream-update':
            return None
        value = event.get('result', {}).get('image')
        if not value:
            return None
        data = base64.b64decode(value.split(',')[-1])
    return Image.open(io.BytesIO(data)).convert('RGB')


def capture(config, state, stop):
    profile = json.loads(Path(config['profile']).read_text())
    while not stop.is_set():
        delay = 3
        try:
            token = capture_token(config['hyperhdr_token_file'])
            with closing(websocket.create_connection(config.get('hyperhdr', 'ws://127.0.0.1:8090'), timeout=1)) as sock:
                sock.send(json.dumps({'command': 'authorize', 'subcommand': 'login', 'token': token, 'tan': 1}))
                if not json.loads(sock.recv()).get('success'):
                    delay = 60
                    raise RuntimeError('HyperHDR authorization failed')
                sock.send(json.dumps({'command': 'ledcolors', 'subcommand': 'imagestream-start', 'tan': 2}))
                detector = PixelDetector(profile)
                last_sample = 0
                while not stop.is_set():
                    try:
                        raw = sock.recv()
                    except websocket.WebSocketTimeoutException:
                        # Reconnect if the image stream stalls, rather than staying subscribed forever.
                        raise RuntimeError('HyperHDR frame timeout')
                    now = time.monotonic()
                    if now-last_sample < .25:
                        continue
                    image = decode_image(raw)
                    if image is None:
                        continue
                    last_sample = now
                    value = detector.sample(image)
                    if value != state.snapshot()['detection']:
                        LOG.info('Detection: %s', value)
                    state.sample(value, now, presentation=detector.presentation)
        except Exception as error:
            state.sample('unknown', time.monotonic(), connected=False)
            LOG.warning('Local capture unavailable: %s', type(error).__name__)
        stop.wait(delay)


class Output:
    def __init__(self, tv, message, send=None, rotation=None, token=None):
        self.tv, self.message = tv.rstrip('/'), message
        self.token = token
        self.send = send or self.request
        self.rotation = rotation
        self.owned = False
        self.active = False
        self.last_send = 0
        self.presentation = None

    def request(self, payload):
        if not self.token or len(self.token) < 24:
            raise ValueError('Receiver token is required')
        req = Request(self.tv+'/notify', data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={'Content-Type': 'application/json', 'Authorization': 'Bearer '+self.token})
        with HTTP.open(req, timeout=1.5) as response:
            result = json.load(response)
        if result.get('success') is not True:
            raise RuntimeError('TVOverlay rejected notification')

    def update(self, active, now, presentation='panel'):
        if presentation not in {'panel', 'fullscreen'}:
            raise ValueError('Invalid overlay presentation')
        new_break = active and not self.active
        self.active = active
        if new_break and self.rotation:
            self.rotation.begin()
        if active and (new_break or now-self.last_send >= 1 or presentation != self.presentation):
            # Keep ownership on an uncertain POST outcome so clear is retried.
            frame = self.rotation.frame(now) if self.rotation else None
            title = frame['stories'][0]['title'] if frame else 'While you wait'
            message = NEWS_STACK_PREFIX + json.dumps(frame, ensure_ascii=False) if frame else self.message()
            self.owned = True
            self.send({'id': presentation+':ad-controller', 'title': title,
                       'message': message, 'duration': 3})
            if self.rotation:
                self.rotation.accepted(now)
            self.last_send = now
            self.presentation = presentation
        elif not active and self.owned:
            self.send({'id': 'fullscreen:clear', 'title': 'Clear', 'duration': 1})
            self.owned = False
            self.last_send = 0


def handler_for(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def reply(self, code, value):
            body = json.dumps(value).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            if self.path != '/status':
                return self.reply(404, {'error': 'not found'})
            self.reply(200, state.snapshot())
        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != '/test':
                return self.reply(404, {'error': 'not found'})
            try:
                value = parse_qs(parsed.query).get('duration', ['15'])[0]
                state.test(int(value))
            except (ValueError, TypeError):
                return self.reply(400, {'error': 'duration must be 0 to 30 seconds'})
            self.reply(200, state.snapshot())
    return Handler


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    stop, state = threading.Event(), State(config.get('app_gate'))
    def shutdown(*_):
        stop.set()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    feeds = config.get('feeds', [])
    headlines = Headlines(feeds, config['news_cache']) if feeds else None
    output = Output(config['tv'], headlines.message if headlines else lambda: 'Your programme returns automatically.',
                    rotation=NewsRotation(headlines) if headlines else None,
                    token=capture_token(config['receiver_token_file']))
    server = ThreadingHTTPServer(('127.0.0.1', int(config.get('status_port', 8767))), handler_for(state))
    workers = [(capture, (config, state, stop)), (server.serve_forever, ())]
    if headlines:
        workers.append((headlines.run, (stop,)))
    for target, arguments in workers:
        threading.Thread(target=target, args=arguments, daemon=True).start()
    if state.app_gate is not None:
        threading.Thread(target=monitor_app, args=(config, state, stop), daemon=True).start()
    LOG.info('Standalone ad controller started; all video and control stay on the capture host and TV')
    try:
        while not stop.is_set():
            try:
                snapshot = state.snapshot()
                output.update(snapshot['active'], time.monotonic(), snapshot['presentation'])
                state.output, state.output_error = output.owned, None
            except Exception as error:
                state.output_error = type(error).__name__
                LOG.warning('TV output unavailable: %s', type(error).__name__)
            stop.wait(.25)
    finally:
        try:
            output.update(False, time.monotonic())
        except Exception:
            LOG.warning('Clear unavailable; TV layer and mute will expire locally')
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
