import io
import json
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from PIL import Image
import pytest
from ad_overlay.controller import (
    NEWS_STACK_PREFIX, Headlines, NewsRotation, Output, State, decode_image, handler_for,
)
from ad_overlay.detection import PixelDetector


def test_stale_capture_and_unknown_release_active_state():
    state = State()
    state.sample('ad', 10)
    assert state.snapshot(11)['active']
    assert not state.snapshot(12)['active']
    state.sample('unknown', 13, connected=False)
    assert not state.snapshot(13)['active']
    state.test(3, now=13)
    assert state.snapshot(15)['active']
    assert not state.snapshot(16)['active']
    state.test(0, now=15)
    assert not state.snapshot(15)['active']


def test_test_duration_rejects_invalid_values():
    for value in [-1, 31, True, 2.5]:
        with pytest.raises(ValueError):
            State().test(value)


def test_notification_refresh_and_immediate_clear_without_dimming():
    calls = []
    output = Output('http://tv:5002', lambda: 'News', calls.append)
    output.update(True, 10)
    output.update(True, 10.5)
    assert len(calls) == 1 and calls[0]['duration'] == 3
    assert calls[0]['id'] == 'panel:ad-controller'
    output.update(True, 11)
    output.update(False, 11.1)
    assert len(calls) == 3 and calls[-1]['id'] == 'fullscreen:clear'
    assert not output.owned


def test_uncertain_display_still_gets_cleared():
    def fail(_):
        raise OSError('lost reply')
    output = Output('http://tv', lambda: '', fail)
    with pytest.raises(OSError):
        output.update(True, 10)
    assert output.owned
    calls = []
    output.send = calls.append
    output.update(False, 11)
    assert calls[0]['id'] == 'fullscreen:clear'


def test_headlines_rss_atom_and_offline_cache(tmp_path):
    assert Headlines.parse(b'<rss><channel><item><title>A</title></item><item><title>A</title></item></channel></rss>') == [{'title': 'A', 'summary': ''}]
    assert Headlines.parse(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title></entry></feed>') == [{'title': 'B', 'summary': ''}]
    cache = tmp_path/'news.json'
    cache.write_text('["Cached news"]')
    assert Headlines([], cache).message() == 'Cached news'
    assert 'programme' in Headlines([], tmp_path/'missing').message()


def test_binary_preview_and_pixel_confirmation():
    image = Image.new('RGB', (10, 10), (230, 210, 100))
    stream = io.BytesIO(); image.save(stream, format='JPEG')
    decoded = decode_image(stream.getvalue())
    detector = PixelDetector({'dimensions': [10, 10], 'patches': [{'point': [.5, .5], 'low': [200, 170, 70], 'high': [255, 240, 165]}]})
    assert [detector.sample(decoded) for _ in range(3)] == ['unknown', 'unknown', 'ad']
    assert decode_image('{"success":true,"command":"ledcolors-imagestream-start"}') is None
    with pytest.raises(RuntimeError):
        decode_image('{"success":false}')
    assert detector.sample(Image.new('RGB', (20, 10))) == 'unknown'


def test_local_health_test_and_cancel_endpoints():
    state = State()
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    url = 'http://127.0.0.1:'+str(server.server_port)
    try:
        assert not json.load(urlopen(url+'/status'))['active']
        req = Request(url+'/test?duration=3', data=b'', method='POST')
        assert json.load(urlopen(req))['active']
        req = Request(url+'/test?duration=0', data=b'', method='POST')
        assert not json.load(urlopen(req))['active']
        with pytest.raises(HTTPError):
            urlopen(Request(url+'/test?duration=60', data=b'', method='POST'))
    finally:
        server.shutdown(); server.server_close(); thread.join()


def label_fixture(background="black"):
    from pathlib import Path
    from ad_overlay.detection import TextLabel
    root = Path(__file__).resolve().parents[1]
    profile = json.loads((root/'ad-profile.json').read_text())
    image = Image.new('RGB', tuple(profile['dimensions']), background)
    label = TextLabel(profile['text_labels'][0])
    image.paste("white", label.box[:2], label.mask)
    return profile, image


def yellow_fixture(center=1077):
    profile, _ = label_fixture()
    image = Image.new("RGB", tuple(profile["dimensions"]))
    image.paste((230, 210, 100), (center-1, 12, center+2, 35))
    return image


def test_white_ad_label_triggers_without_yellow_bar():
    profile, image = label_fixture()
    detector = PixelDetector(profile)
    assert [detector.sample(image) for _ in range(3)] == ['unknown', 'unknown', 'ad']
    black = Image.new('RGB', image.size)
    assert detector.sample(black) == 'ad'
    assert detector.sample(black) == 'clear'


def test_label_tolerates_recompression_and_one_pixel_shift():
    from PIL import ImageChops
    from ad_overlay.detection import TextLabel
    profile, image = label_fixture()
    label = TextLabel(profile['text_labels'][0])
    for quality in [40, 60, 80]:
        stream = io.BytesIO(); image.save(stream, format='JPEG', quality=quality)
        assert label.matches(Image.open(io.BytesIO(stream.getvalue())))
    for dx, dy in [(-1, -1), (1, 1), (0, 1), (1, 0)]:
        assert label.matches(ImageChops.offset(image, dx, dy))


def test_shifted_white_ad_label_triggers_panel():
    from PIL import ImageChops
    profile, image = label_fixture()
    detector = PixelDetector(profile)
    frames = [ImageChops.offset(image, 17, -8), ImageChops.offset(image, 18, -9)]
    assert [detector.sample(frame) for frame in [*frames, frames[0]]] == ['unknown', 'unknown', 'ad']
    assert detector.presentation == 'panel'


def test_label_rejects_bright_regions_wrong_position_and_missing_letter():
    from PIL import ImageChops
    from ad_overlay.detection import TextLabel
    profile, image = label_fixture()
    label = TextLabel(profile['text_labels'][0])
    for color in ['white', 'gray', 'yellow', 'black']:
        assert not label.matches(Image.new('RGB', image.size, color))
    assert not label.matches(ImageChops.offset(image, 8, 0))
    image.paste((0,0,0), (1204,21,1222,38))
    assert not label.matches(image)


def test_label_on_red_and_varied_backgrounds():
    from pathlib import Path
    from ad_overlay.detection import TextLabel
    profile, image = label_fixture()
    config = profile['text_labels'][0]
    label = TextLabel(config)
    _, image = label_fixture((130, 10, 20))
    assert label.matches(image)
    # Retain the exact glyph shape while changing the background hue/brightness.
    for color in [(130, 10, 20), (10, 110, 45), (20, 40, 150), (140, 140, 140)]:
        crop = Image.new('RGB', label.mask.size, color)
        crop.paste(Image.new('RGB', crop.size, (240, 240, 240)), mask=label.mask)
        image.paste(crop, tuple(config['box'][:2]))
        assert label.matches(image)
        crop.paste(color, (18, 0, crop.width, crop.height))
        image.paste(crop, tuple(config['box'][:2]))
        assert not label.matches(image)


def test_news_summary_parsing_and_rotation_survives_breaks_and_restart(tmp_path):
    items = Headlines.parse(b'<rss><channel><item><title>A</title><description>&lt;p&gt;A brief &amp;amp; useful summary.&lt;/p&gt;</description></item></channel></rss>')
    assert items == [{'title': 'A', 'summary': 'A brief & useful summary.'}]
    news = Headlines([], tmp_path/'news.json')
    news.items = items + [{'title': 'B', 'summary': 'Next story'}, {'title': 'C', 'summary': 'Third story'}]
    rotation = NewsRotation(news)
    calls = []
    output = Output('http://tv', news.message, calls.append, rotation=rotation)
    output.update(True, 10)
    initial = news_frame(calls[-1])
    assert calls[-1]['title'] == 'A' and initial['stories'][0] == items[0]
    assert [row['title'] for row in initial['stories']] == ['A', 'B', 'C']
    news.items = [news.items[0], {'title': 'New', 'summary': 'Replacement'}, news.items[2]]
    output.update(True, 27)
    assert news_frame(calls[-1]) == initial
    output.update(True, 28, 'fullscreen')
    assert calls[-1]['id'] == 'fullscreen:ad-controller'
    successor = news_frame(calls[-1])
    assert successor['break'] == initial['break']
    assert successor['sequence'] == 1
    assert [row['title'] for row in successor['stories']] == ['B', 'C', 'A']
    output.update(False, 29)
    output.update(True, 30)
    assert calls[-1]['title'] == 'C'
    assert news_frame(calls[-1])['break'] != initial['break']
    restarted = NewsRotation(news)
    restarted.begin()
    assert restarted.frame(31)['stories'][0]['title'] == 'A'


def news_frame(notification):
    assert notification['message'].startswith(NEWS_STACK_PREFIX)
    return json.loads(notification['message'][len(NEWS_STACK_PREFIX):])


def test_news_retry_does_not_skip_and_failed_clear_does_not_merge_breaks(tmp_path):
    news = Headlines([], tmp_path/'news.json')
    news.items = [{'title': title, 'summary': ''} for title in 'ABC']
    calls = []

    def lose_reply(notification):
        calls.append(notification)
        raise OSError('lost TV reply')

    rotation = NewsRotation(news)
    output = Output('http://tv', news.message, calls.append, rotation=rotation)
    output.update(True, 10)
    output.send = lose_reply
    with pytest.raises(OSError):
        output.update(True, 28)
    failed = news_frame(calls[-1])
    assert json.loads(rotation.path.read_text())['last_title'] == 'A'
    output.send = calls.append
    output.update(True, 60)
    assert news_frame(calls[-1]) == failed
    output.update(True, 61)
    assert calls[-1]['title'] == 'B'
    output.send = lose_reply
    with pytest.raises(OSError):
        output.update(False, 62)
    output.send = calls.append
    output.update(True, 62.1)
    assert calls[-1]['title'] == 'C'
    assert news_frame(calls[-1])['break'] != failed['break']


def test_news_stack_migrates_legacy_cursor_and_stays_bounded(tmp_path):
    news = Headlines([], tmp_path/'news.json')
    position = tmp_path/'news-position.json'
    position.write_text('{"last_title": "A"}')
    news.items = [{'title': title, 'summary': ''} for title in 'ABCDEFG']
    rotation = NewsRotation(news)
    rotation.begin()
    assert [item['title'] for item in rotation.frame(10)['stories']] == list('BCDEFG')
    rotation.accepted(10)
    rotation.frame(28)
    rotation.accepted(28)
    for now, title in [(46, 'D'), (64, 'E'), (82, 'F'), (100, 'G'), (118, 'A')]:
        assert rotation.frame(now)['stories'][0]['title'] == title
        rotation.accepted(now)
    news.items = []
    rotation.begin()
    assert rotation.frame(150)['stories'][0]['title'] == 'While you wait'
    rotation.accepted(150)
    assert json.loads(position.read_text())['last_title'] == 'A'


def test_news_refresh_is_hourly_and_preserves_offline_cache(tmp_path):
    news = Headlines([], tmp_path/'news.json')
    news.items = [{'title': 'Cached', 'summary': 'Still available'}]
    news.refresh()
    assert news.items[0]['title'] == 'Cached'
    class Stop:
        done = False
        def is_set(self): return self.done
        def wait(self, duration):
            assert duration == 3600
            self.done = True
    news.run(Stop())


def test_yellow_uses_fullscreen_text_alone_uses_panel_and_switch_is_confirmed():
    profile, text = label_fixture()
    yellow = text.copy()
    for patch in profile['patches']:
        x,y = patch['point']; x=round(x*(yellow.width-1)); y=round(y*(yellow.height-1))
        yellow.paste((230,210,100),(x-1,y-1,x+2,y+2))
    detector = PixelDetector(profile)
    for _ in range(3): detector.sample(yellow)
    assert detector.state == 'ad' and detector.presentation == 'fullscreen'
    detector.sample(text)
    assert detector.presentation == 'fullscreen'
    detector.sample(text); detector.sample(text)
    assert detector.state == 'ad' and detector.presentation == 'panel'
    calls = []
    output = Output('http://tv', lambda:'News', calls.append)
    output.update(True, 10, 'fullscreen')
    output.update(True, 10.1, 'panel')
    assert [x['id'] for x in calls] == ['fullscreen:ad-controller', 'panel:ad-controller']
    output.update(False, 11, 'panel')
    assert calls[-1]['id'] == 'fullscreen:clear'


def test_ad_text_on_light_translucent_badge():
    from pathlib import Path
    from ad_overlay.detection import TextLabel
    profile, image = label_fixture()
    label = TextLabel(profile['text_labels'][0])
    _, image = label_fixture((164, 164, 164))
    assert label.matches(image)
    for quality in [40,60,80]:
        stream=io.BytesIO(); image.save(stream,format='JPEG',quality=quality)
        assert label.matches(Image.open(io.BytesIO(stream.getvalue())))


def test_yellow_requires_dark_badge_edge_and_rejects_yellow_scenery():
    from pathlib import Path
    profile, _ = label_fixture()
    image = Image.new('RGB',tuple(profile['dimensions']))
    root=Path(__file__).resolve().parents[1]
    image = yellow_fixture(1147)
    d=PixelDetector(profile)
    for _ in range(3): d.sample(image)
    assert d.state=='ad' and d.presentation=='fullscreen'
    for color in [(230,210,100),(255,220,110)]:
        d=PixelDetector(profile)
        for _ in range(3): d.sample(Image.new('RGB',image.size,color))
        assert d.state=='clear'
    # Even yellow at all three old sample points is insufficient on a bright badge.
    image.paste((160,160,160),(1153,12,1158,35))
    d=PixelDetector(profile)
    for _ in range(3): d.sample(image)
    assert d.state=='clear'


def test_multi_ad_capture_is_detected_across_badge_widths():
    from pathlib import Path
    from PIL import ImageChops
    profile, _ = label_fixture()
    image = yellow_fixture()
    # Synthetic multi-ad bar is at 1077; exercise endpoints and intermediate widths.
    for center in [1020, 1045, 1077, 1100, 1147, 1180]:
        shifted = ImageChops.offset(image, center-1077, 0)
        detector = PixelDetector(profile)
        assert [detector.sample(shifted) for _ in range(3)] == ['unknown','unknown','ad']
        assert detector.presentation == 'fullscreen'
    for center in [1000, 1200]:
        shifted = ImageChops.offset(image, center-1077, 0)
        detector = PixelDetector(profile)
        for _ in range(3): detector.sample(shifted)
        assert detector.state == 'clear'


def test_search_needs_one_aligned_bar_and_dark_edge():
    profile, _ = label_fixture()
    for scattered, bright_right in [(True,False), (False,True)]:
        image = Image.new('RGB',tuple(profile['dimensions']))
        for index, patch in enumerate(profile['patches']):
            x = 1077 + (index*15 if scattered else 0)
            y = round(patch['point'][1]*(image.height-1))
            image.paste((230,210,100),(x-1,y-1,x+2,y+2))
            if bright_right:
                image.paste((180,180,180),(x+6,y-1,x+11,y+2))
        detector = PixelDetector(profile)
        for _ in range(3): detector.sample(image)
        assert detector.state == 'clear'


def test_search_retains_temporal_confirmation_and_clear():
    from pathlib import Path
    profile, _ = label_fixture()
    image = yellow_fixture()
    blank = Image.new('RGB',image.size)
    detector = PixelDetector(profile)
    assert detector.sample(image) == 'unknown'
    assert detector.sample(blank) != 'ad'
    assert [detector.sample(image) for _ in range(3)] == ['unknown','unknown','ad']
    assert detector.sample(blank) == 'ad'
    assert detector.sample(blank) == 'clear'


def test_search_rejects_unsafe_or_unguarded_ranges():
    import copy
    profile, _ = label_fixture()
    for low, high in [(-1,1180), (1180,1020), (1020,1280), (1020.5,1180), (True,1180)]:
        invalid = copy.deepcopy(profile)
        invalid['yellow_search'] = {'min_x': low, 'max_x': high}
        with pytest.raises(ValueError): PixelDetector(invalid)
    del profile['yellow_guard']
    with pytest.raises(ValueError): PixelDetector(profile)


def test_netflix_gate_blocks_other_apps_unknown_and_stale_state():
    state = State({'packages': ['com.netflix.ninja']})
    state.sample('ad', 10)
    assert not state.snapshot(10)['active']
    state.observe_app('com.crunchyroll.crunchyroid', 10)
    assert not state.snapshot(10)['active']
    state.observe_app('com.netflix.ninja', 10)
    assert state.snapshot(11)['active']
    state.sample('ad', 13)
    assert not state.snapshot(13)['active']
    state.observe_app('com.netflix.ninja', 13, 'Disconnected')
    assert not state.snapshot(13)['active']
    state.observe_app('com.netflix.ninja', 13)
    assert state.snapshot(13)['active']
    state.observe_app(None, 13.1, 'TimeoutExpired')
    assert not state.snapshot(13.1)['active']


def test_foreground_parser_ignores_netflix_history_and_ambiguous_activities():
    from ad_overlay.controller import foreground_package
    active = 'mResumedActivity: ActivityRecord{b74393 u0 com.crunchyroll.crunchyroid/.Player t7605}'
    history = '* Hist #1: ActivityRecord{fff u0 com.netflix.ninja/.Main t7}'
    assert foreground_package(active+'\n'+history) == 'com.crunchyroll.crunchyroid'
    netflix = 'topResumedActivity=ActivityRecord{fff u0 com.netflix.ninja/.Main t7}'
    assert foreground_package(netflix) == 'com.netflix.ninja'
    assert foreground_package(history) is None
    assert foreground_package(active+'\n'+netflix) is None


def test_hyperhdr_frame_to_authenticated_receiver_and_lost_capture(monkeypatch, tmp_path):
    """Exercise the real capture decoder and HTTP sender against synthetic peers."""
    import base64
    import time
    from http.server import BaseHTTPRequestHandler
    from types import SimpleNamespace
    import ad_overlay.controller as controller

    token = "fixture-token-for-tests-only"
    received = []
    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers["Authorization"], data["id"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"success":true}')

    profile, image = label_fixture()
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(profile))
    credential = tmp_path / "capture-token"
    credential.write_text(token)
    encoded = io.BytesIO()
    image.save(encoded, format="PNG")
    encoded_frame = json.dumps({"command": "ledcolors-imagestream-update",
        "result": {"image": base64.b64encode(encoded.getvalue()).decode()}})
    sent = []
    state = State()
    stop = threading.Event()

    class HyperHDR:
        reply = iter(['{"success":true}', encoded_frame, encoded_frame, encoded_frame])
        def send(self, body):
            sent.append(json.loads(body))
        def recv(self):
            try:
                return next(self.reply)
            except StopIteration:
                stop.set()
                raise controller.websocket.WebSocketTimeoutException()
        def close(self):
            pass

    clock = iter(range(1, 100))
    monkeypatch.setattr(controller, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(controller.websocket, "create_connection", lambda *args, **kwargs: HyperHDR())
    events = []
    sample = state.sample
    def record(value, now, **kwargs):
        sample(value, now, **kwargs)
        events.append(state.snapshot(now))
    monkeypatch.setattr(state, "sample", record)
    controller.capture({"profile": str(profile_path), "hyperhdr_token_file": str(credential)}, state, stop)
    assert sent[0]["token"] == token and sent[1]["subcommand"] == "imagestream-start"
    assert any(item["active"] and item["presentation"] == "panel" for item in events)
    assert not events[-1]["active"]

    server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        output = Output("http://127.0.0.1:" + str(server.server_port), lambda: "Demo", token=token)
        for now, event in enumerate(events, start=10):
            output.update(event["active"], now, event["presentation"])
        assert received == [
            ("/notify", "Bearer " + token, "panel:ad-controller"),
            ("/notify", "Bearer " + token, "fullscreen:clear"),
        ]
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
