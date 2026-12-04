import os

os.environ["DASHBOARD_TOKEN"] = "test-only-token"
os.environ["DASHBOARD_CONTENT_CONFIG"] = "/tmp/tv-dashboard-test-unconfigured.json"
from fastapi.testclient import TestClient
from app import app
import app as server

client = TestClient(app)
headers = {"Authorization": "Bearer test-only-token"}


def test_auth():
    assert client.get("/screen").status_code == 401


def test_screensaver_configuration_and_video_ranges(tmp_path, monkeypatch):
    import app as server

    directory = tmp_path / 'playlist'
    directory.mkdir()
    (directory / 'scene.mp4').write_bytes(b'0123456789')
    (directory / 'fallback.mp4').write_bytes(b'fallback')
    (tmp_path / 'outside.mp4').write_bytes(b'outside')
    (directory / 'escape.mp4').symlink_to(tmp_path / 'outside.mp4')
    monkeypatch.setattr(server, 'configuration', lambda: {
        'screensaver': {
            'enabled': True,
            'directory': str(directory),
            'playlist': ['../outside.mp4', 'scene.mp4', 'escape.mp4', 'scene.mp4'],
            'fallback': 'fallback.mp4',
            'widgets': ['news', 'weather', 'apps'],
        },
    })

    assert client.get('/screensaver').status_code == 401
    response = client.get('/screensaver', headers=headers)
    assert response.status_code == 200
    spec = response.json()
    assert spec['idle_seconds'] == 120 and spec['width_fraction'] == 0.20
    assert [p['id'] for p in spec['document']['panels']] == ['news', 'weather', 'apps']
    assert len(spec['playlist']) == 1
    assert str(tmp_path) not in response.text

    feature, = spec['playlist']
    assert client.get(feature).status_code == 401
    assert client.head(feature, headers=headers).headers['content-length'] == '10'
    partial = client.get(feature, headers=headers | {'Range': 'bytes=2-5'})
    assert partial.status_code == 206 and partial.content == b'2345'
    assert partial.headers['content-range'] == 'bytes 2-5/10'
    assert client.get(spec['fallback'], headers=headers).content == b'fallback'
    assert client.get('/media/screensaver/missing', headers=headers).status_code == 404
    (directory / 'scene.mp4').unlink()
    fallback_only = client.get('/screensaver', headers=headers).json()
    assert fallback_only['playlist'] == [spec['fallback']]
    assert fallback_only['fallback'] is None


def test_screensaver_disabled_without_configuration(monkeypatch):
    import app as server

    monkeypatch.setattr(server, 'configuration', lambda: None)
    assert client.get('/screensaver', headers=headers).status_code == 404


def test_screensaver_rain_time_uses_local_hour_and_ignores_trace_amounts():
    from datetime import datetime
    from screensaver import next_rain_hour

    now = datetime.fromisoformat('2026-12-01T22:30:00-08:00')
    weather = {'rain_chart': [
        {'time': '2026-12-02T06:00:00+00:00', 'value': 0.001},
        {'time': '2026-12-02T09:00:00+00:00', 'value': 0.01},
    ]}
    assert next_rain_hour(weather, 'America/Los_Angeles', now) == 'Rain around 1 am tomorrow'
    assert next_rain_hour({}, 'America/Los_Angeles', now) == ''


def test_screensaver_forecast_has_six_local_clock_hours_and_keeps_missing_values():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from screensaver import forecast_window

    zone = ZoneInfo('America/Los_Angeles')
    now = datetime.fromisoformat('2026-12-01T22:30:00-08:00')
    weather = {'chart_hours': [
        {'time': '2026-12-02T05:00:00+00:00', 'temperature': 41, 'rain': 12},
        {'time': '2026-12-02T06:00:00+00:00', 'temperature': 40, 'rain': 0},
        {'time': '2026-12-02T08:00:00+00:00', 'temperature': 38, 'rain': None},
        {'time': '2026-12-02T11:00:00+00:00', 'temperature': 37, 'rain': 22},
        {'time': '2026-12-02T12:00:00+00:00', 'temperature': 36, 'rain': 70},
    ]}

    points = forecast_window(weather, zone, now)

    assert [point['label'] for point in points] == ['10pm', '11pm', '12am', '1am', '2am', '3am']
    assert [point['temperature'] for point in points] == [40, None, 38, None, None, 37]
    assert [point['precipitation'] for point in points] == [0, None, None, None, None, 22]
    assert forecast_window({'screensaver_hours': [
        {'time': '2026-12-01T22:00', 'temperature': 35, 'rain': 20}
    ]}, zone, now)[0] == {'label': '10pm', 'temperature': 35, 'precipitation': 20}


def test_navigation():
    home = client.get("/screen", headers=headers).json()
    assert len(home["panels"]) == 7
    detail = client.post(
        "/actions", headers=headers, json={"action_id": "music", "request_id": "1"}
    ).json()
    assert detail["detail"] and len(detail["panels"][0]["actions"]) == 3
    assert not client.post(
        "/actions", headers=headers, json={"action_id": "back", "request_id": "2"}
    ).json()["detail"]


def test_unknown_action():
    assert (
        client.post(
            "/actions", headers=headers, json={"action_id": "bad", "request_id": "3"}
        ).status_code
        == 400
    )


def test_activation():
    with client.websocket_connect("/events", headers=headers) as ws:
        assert client.post("/activate", headers=headers).json()["connected"] == 1
        assert ws.receive_json()["type"] == "activate"


def test_unconfigured_launch():
    assert (
        client.post(
            "/actions",
            headers=headers,
            json={"action_id": "launch:netflix", "request_id": "4"},
        ).status_code
        == 501
    )


def test_replayed_action_does_not_toggle_twice():
    payload = {"action_id": "pause", "request_id": "repeat-1"}
    first = client.post("/actions", headers=headers, json=payload).json()
    second = client.post("/actions", headers=headers, json=payload).json()
    assert first == second


def test_protocol_bounds():
    import pytest
    from pydantic import ValidationError
    from protocol import Screen

    value = client.get("/screen", headers=headers).json()
    Screen.model_validate(value)
    value["columns"] = 0
    with pytest.raises(ValidationError):
        Screen.model_validate(value)


def test_launch_acknowledgement_and_replay(monkeypatch):
    import app as server
    from types import SimpleNamespace

    commands = []
    monkeypatch.setenv("DASHBOARD_FIRE_ADB", "test-device:5555")

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="Events injected: 1")

    monkeypatch.setattr(server.subprocess, "run", run)
    payload = {"action_id": "launch:netflix", "request_id": "launch-ack-01"}
    first = client.post("/actions", headers=headers, json=payload)
    assert first.status_code == 200 and first.json()["dismiss"]
    assert client.post("/actions", headers=headers, json=payload).json() == first.json()
    assert len(commands) == 1 and "com.netflix.ninja" in commands[0]


def test_failed_launch_keeps_dashboard(monkeypatch):
    import app as server
    from types import SimpleNamespace

    monkeypatch.setenv("DASHBOARD_FIRE_ADB", "test-device:5555")
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=""),
    )
    response = client.post(
        "/actions",
        headers=headers,
        json={"action_id": "launch:plex", "request_id": "launch-fail-01"},
    )
    assert response.status_code == 502 and "dismiss" not in response.json()


def test_live_update():
    document = client.get("/screen", headers=headers).json()
    document["title"] = "Updated from Python"
    with client.websocket_connect("/events", headers=headers) as ws:
        assert client.post("/update", headers=headers, json=document).status_code == 200
        event = ws.receive_json()
        assert (
            event["type"] == "update"
            and event["screen"]["title"] == "Updated from Python"
        )


def test_media_control_preserves_view():
    overview = client.post(
        "/actions",
        headers=headers,
        json={"action_id": "pause", "request_id": "view-home", "screen_id": "home"},
    ).json()
    detail = client.post(
        "/actions",
        headers=headers,
        json={"action_id": "pause", "request_id": "view-detail", "screen_id": "music"},
    ).json()
    assert overview["id"] == "home" and not overview["detail"]
    assert detail["id"] == "music" and detail["detail"]


def test_asymmetric_overview_contract(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    document = client.get(
        "/screen", headers=dict(headers, **{"X-Dashboard-Private": "email"})
    ).json()
    panels = {p["id"]: p for p in document["panels"]}
    assert document["layout"] == "columns"
    assert (
        panels["weather"]["region"] == "main"
        and panels["weather"]["height"] < panels["agenda"]["height"]
    )
    assert len(panels["agenda"]["data"]["items"]) == 7
    assert (
        panels["email"]["region"] == "rail"
        and len(panels["email"]["data"]["items"]) >= 7
    )
    assert panels["apps"]["region"] == "dock"


def test_tv_app_launch_supports_leanback(monkeypatch):
    import app as server
    from types import SimpleNamespace

    commands = []
    monkeypatch.setenv("DASHBOARD_FIRE_ADB", "test-device:5555")

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="Events injected: 1")

    monkeypatch.setattr(server.subprocess, "run", run)
    response = client.post(
        "/actions",
        headers=headers,
        json={"action_id": "launch:crunchyroll", "request_id": "crunchyroll-launch"},
    )
    assert response.status_code == 200 and response.json()["dismiss"]
    assert "com.crunchyroll.crunchyroid" in commands[0]
    assert "android.intent.category.LEANBACK_LAUNCHER" in commands[0]


def test_live_spotify_controls_are_not_demo_state(monkeypatch):
    import app as server

    calls = []
    monkeypatch.setattr(server, "configuration", lambda: {"spotify": {"enabled": True}})
    monkeypatch.setattr(server.content, "control", lambda action: calls.append(action))
    result = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "skip",
            "request_id": "real-spotify-1",
            "screen_id": "music",
        },
    )
    assert result.status_code == 200 and result.json()["id"] == "music"
    assert calls == ["skip"]
    client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "skip",
            "request_id": "real-spotify-1",
            "screen_id": "music",
        },
    )
    assert calls == ["skip"]


def test_live_spotify_failure_is_visible(monkeypatch):
    import app as server

    monkeypatch.setattr(server, "configuration", lambda: {"spotify": {"enabled": True}})

    def fail(action):
        raise RuntimeError("disconnected")

    monkeypatch.setattr(server.content, "control", fail)
    response = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "pause",
            "request_id": "real-spotify-fail",
            "screen_id": "music",
        },
    )
    assert response.status_code == 503


def test_news_selection_returns_browser_url(monkeypatch):
    import app as server

    monkeypatch.setattr(server, "configuration", lambda: {})
    monkeypatch.setattr(
        server.content,
        "get",
        lambda name: {
            "data": {"items": [{"key": "abcd", "url": "https://example.org/story"}]}
        },
    )
    response = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "news:abcd",
            "request_id": "browser-news-1",
            "screen_id": "news",
        },
    )
    assert response.status_code == 200
    assert response.json()["id"] == "news"
    assert response.json()["open_url"] == "https://example.org/story"
    assert not response.json()["dismiss"]


def test_news_rejects_non_web_browser_url(monkeypatch):
    import app as server

    monkeypatch.setattr(server, "configuration", lambda: {})
    monkeypatch.setattr(
        server.content,
        "get",
        lambda name: {
            "data": {"items": [{"key": "bad", "url": "javascript:alert(1)"}]}
        },
    )
    response = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "news:bad",
            "request_id": "browser-news-bad",
            "screen_id": "news",
        },
    )
    assert response.status_code == 400


def test_source_switch_preserves_configuration_and_does_not_play(monkeypatch, tmp_path):
    import app as server
    import providers

    config = {
        "music_source": "spotify",
        "calendars": [{"name": "Personal", "url": "private-example"}],
    }
    monkeypatch.setattr(server, "configuration", lambda: config.copy())
    file = tmp_path / "content.json"
    monkeypatch.setattr(providers, "CONFIG", file)

    def control(action):
        raise AssertionError("Source selection must not control playback")

    monkeypatch.setattr(server.content, "control", control)
    response = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "source:mpd",
            "request_id": "switch-source-test",
            "screen_id": "music",
        },
    )
    assert response.status_code == 200
    import json

    saved = json.loads(file.read_text())
    assert saved["music_source"] == "mpd" and saved["calendars"] == config["calendars"]


def test_artwork_is_authenticated(monkeypatch):
    import artwork

    monkeypatch.setattr(
        artwork,
        "cached_artwork",
        lambda key: (b"\xff\xd8\xfftest", "image/jpeg") if key == "known" else None,
    )
    assert client.get("/artwork/mpd/known").status_code == 401
    response = client.get("/artwork/mpd/known", headers=headers)
    assert (
        response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    )
    assert response.headers["cache-control"].startswith("private")
    assert client.get("/artwork/mpd/missing", headers=headers).status_code == 404


def test_email_privacy_default_and_direct_access(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    public = client.get("/screen", headers=headers).json()
    assert all(p["type"] not in {"email", "email_detail"} for p in public["panels"])
    for screen_id in ("email", "email:0123456789abcdef"):
        result = client.get("/screen", headers=headers, params={"screen_id": screen_id})
        assert result.status_code == 200 and result.json()["id"] == "home"
    result = client.post(
        "/actions",
        headers=headers,
        json={"action_id": "email", "request_id": "private-blocked"},
    )
    assert result.json()["id"] == "home"


def test_email_private_cache_cannot_leak(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    payload = {"action_id": "email", "request_id": "private-replay"}
    unlocked = dict(headers, **{"X-Dashboard-Private": "email"})
    assert (
        client.post("/actions", headers=unlocked, json=payload).json()["id"] == "email"
    )
    assert client.post("/actions", headers=headers, json=payload).json()["id"] == "home"
    # An ordinary action response may also contain the private rail.
    payload = {"action_id": "back", "request_id": "private-back-replay"}
    assert any(
        p["type"] == "email"
        for p in client.post("/actions", headers=unlocked, json=payload).json()[
            "panels"
        ]
    )
    assert all(
        p["type"] != "email"
        for p in client.post("/actions", headers=headers, json=payload).json()["panels"]
    )


def test_email_pushes_are_public(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    unlocked = dict(headers, **{"X-Dashboard-Private": "email"})
    private = client.get("/screen", headers=unlocked).json()
    assert any(p["type"] == "email" for p in private["panels"])
    with client.websocket_connect("/events", headers=headers) as ws:
        client.post("/update", headers=headers, json=private)
        assert all(p["type"] != "email" for p in ws.receive_json()["screen"]["panels"])
        client.post("/activate", headers=headers)
        assert all(p["type"] != "email" for p in ws.receive_json()["screen"]["panels"])


def test_apple_tv_shortcut_targets_the_installed_fire_tv_app(monkeypatch):
    import app as server
    from types import SimpleNamespace

    home = client.get("/screen", headers=headers).json()
    apps = next(panel for panel in home["panels"] if panel["id"] == "apps")
    shortcut = next(
        action for action in apps["actions"] if action["id"] == "launch:appletv"
    )
    assert shortcut["label"] == "Apple TV"
    icon_packages = {
        icon["action_id"]: icon["package_name"] for icon in apps["data"]["icons"]
    }
    assert icon_packages == {
        "launch:" + key: package for key, package in server.PACKAGES.items()
    }
    assert icon_packages["launch:appletv"] == "com.apple.atve.amazon.appletv"
    assert "launch:moonlight" not in icon_packages
    assert all(action["id"] != "html" for action in apps["actions"])
    monkeypatch.setenv("DASHBOARD_FIRE_ADB", "test-device:5555")
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="Events injected: 1")

    monkeypatch.setattr(server.subprocess, "run", run)
    result = client.post(
        "/actions",
        headers=headers,
        json={"action_id": shortcut["id"], "request_id": "apple-tv-launch"},
    )
    assert result.status_code == 200 and result.json()["dismiss"]
    assert "com.apple.atve.amazon.appletv" in commands[0]


def test_explicit_browse_buttons_choose_source_without_player_commands(monkeypatch, tmp_path):
    import json
    import app as server
    import providers
    import music_browse
    from protocol import Screen, Theme
    path = tmp_path / 'content.json'
    path.write_text(json.dumps({'music_source': 'mpd', 'mpd': {'enabled': True}, 'spotify': {'enabled': True}}))
    monkeypatch.setattr(providers, 'CONFIG', path)
    monkeypatch.setattr(server, 'configuration', lambda: json.loads(path.read_text()))
    calls = []
    def browse(action, theme, config):
        calls.append((action.action_id, config['music_source']))
        return Screen(id='home', title='Test', theme=Theme(), panels=[])
    monkeypatch.setattr(music_browse, 'handle', browse)
    for source in ['spotify', 'mpd']:
        result = client.post('/actions', headers=headers, json={
            'action_id': 'music:browse:' + source,
            'request_id': 'explicit-browse-' + source, 'screen_id': 'music',
        })
        assert result.status_code == 200, result.text
        assert json.loads(path.read_text())['music_source'] == source
    assert calls == [('music:browse', 'spotify'), ('music:browse', 'mpd')]
    assert path.stat().st_mode & 0o777 == 0o600


def test_player_card_control_uses_explicit_source_and_deduplicates(monkeypatch):
    import app as server
    from protocol import Screen, Theme
    calls = []
    selected = []
    monkeypatch.setattr(server, 'configuration', lambda: {'music_source': 'mpd'})
    monkeypatch.setattr(server.content, 'control', lambda command, source=None: calls.append((source, command)))
    monkeypatch.setattr(server, 'select_music_source', lambda config, source: selected.append(source))
    monkeypatch.setattr(server, 'screen', lambda detail=None: Screen(id='music', title='Music', theme=Theme(), panels=[]))
    payload = {'action_id': 'music:control:spotify:pause', 'screen_id': 'music', 'request_id': 'independent-player-control'}
    for _ in range(2):
        assert client.post('/actions', headers=headers, json=payload).status_code == 200
    assert calls == [('spotify', 'pause')]
    assert selected == ['spotify']
    payload.update(action_id='music:control:spotify:arbitrary', request_id='invalid-player-control')
    assert client.post('/actions', headers=headers, json=payload).status_code == 400
