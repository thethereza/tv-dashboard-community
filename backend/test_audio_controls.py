"""Audio device targets, availability and dashboard actions without changing HA."""

import os

os.environ.setdefault("DASHBOARD_TOKEN", "test-only-token")
os.environ.setdefault('DASHBOARD_CONTENT_CONFIG', '/tmp/tv-dashboard-test-unconfigured.json')
import pytest
import audio_controls as audio
import live_screen
from protocol import Panel
from widgets import WidgetContent


AUDIO_CONFIG = {
    "home_assistant": {"enabled": True, "amplifier_entity": "switch.demo_amp", "movie_scene": "scene.demo_movie"},
    "audio_output": {"enabled": True, "sink": "demo-output"},
}


def test_amplifier_reads_real_state_and_uses_explicit_services(monkeypatch):
    import json
    calls = []
    monkeypatch.setattr(audio, "read", lambda config, path: {"state": "off"})
    monkeypatch.setattr(audio, "sink_volume", lambda config: 29)
    monkeypatch.setattr(audio, "request", lambda cfg, path, data: calls.append((path, json.loads(data)["entity_id"])))
    assert audio.status(AUDIO_CONFIG) == {"amplifier": "off", "volume_percent": 29, "volume_status": "ready"}
    for action in ("audio:amp-on", "audio:amp-off", "audio:movie"):
        audio.control(action, AUDIO_CONFIG)
    assert calls == [
        ("services/switch/turn_on", "switch.demo_amp"),
        ("services/switch/turn_off", "switch.demo_amp"),
        ("services/scene/turn_on", "scene.demo_movie"),
    ]
    with pytest.raises(ValueError):
        audio.control("audio:arbitrary", AUDIO_CONFIG)


def test_audio_panel_disables_unknown_power_and_preserves_on_state(monkeypatch):
    state = {"state": "ready", "data": {"amplifier": "on"}}
    monkeypatch.setattr(live_screen.content, "get", lambda name: state)
    renderer = object.__new__(live_screen.LiveWidgets)
    renderer.detail = None
    renderer.music = {"data": {"paused": False}}
    panel = Panel(
        id="music.controls",
        type="audio_controls",
        title="Audio",
        action_id="music",
        data=WidgetContent(),
    )
    renderer.audio_panel(panel)
    assert panel.data["rows"][1][0]["selected"]
    assert panel.data["rows"][1][0]["id"] == "audio:amp-off"
    assert panel.data["rows"][2][0]["id"] == "audio:movie"
    state["state"] = "stale"
    renderer.audio_panel(panel)
    assert not panel.data["rows"][1][0]["enabled"]
    assert panel.data["rows"][1][0]["label"] == "AMP"


def test_audio_route_deduplicates_scene_activation(monkeypatch):
    import app as server
    from fastapi.testclient import TestClient

    calls = []
    monkeypatch.setattr(audio, "control", lambda action, config: calls.append(action))
    monkeypatch.setattr(server.content, "refresh_one", lambda *args: None)
    # Use a synthetic dashboard; no provider requests or home actions in tests.
    from screens import build_screen
    from protocol import Theme

    monkeypatch.setattr(
        server,
        "screen",
        lambda detail=None: build_screen(detail, server.music_state, Theme()),
    )
    client = TestClient(server.app)
    headers = {"Authorization": "Bearer " + server.TOKEN}
    data = {
        "action_id": "audio:movie",
        "screen_id": "home",
        "request_id": "test-audio-scene",
    }
    for _ in range(2):
        response = client.post("/actions", headers=headers, json=data)
        assert response.status_code == 200
    assert calls == ["audio:movie"]


def test_queue_route_uses_stable_id_without_replacing_queue(monkeypatch):
    import app as server
    import music_sources
    from fastapi.testclient import TestClient
    from screens import build_screen
    from protocol import Theme

    calls = []
    monkeypatch.setattr(server, "configuration", lambda: {"music_source": "mpd"})
    monkeypatch.setattr(server.content, "refresh_one", lambda *args: None)
    monkeypatch.setattr(
        server,
        "screen",
        lambda detail=None: build_screen(detail, server.music_state, Theme()),
    )
    monkeypatch.setattr(
        music_sources, "play_queue_entry", lambda config, id: calls.append(id)
    )
    client = TestClient(server.app)
    headers = {"Authorization": "Bearer " + server.TOKEN}
    for _ in range(2):
        reply = client.post(
            "/actions",
            headers=headers,
            json={
                "action_id": "queue:play:42",
                "screen_id": "music",
                "request_id": "test-queue-jump",
            },
        )
        assert reply.status_code == 200
    assert calls == ["42"]
    reply = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "queue:play:bad",
            "screen_id": "music",
            "request_id": "test-queue-invalid",
        },
    )
    assert reply.status_code == 400


def test_audio_layout_replaces_camera_and_stacks_music_controls():
    from screens import build_screen
    from protocol import Theme

    state = {"paused": False, "track": 0, "volume": 40}
    home = build_screen(None, state, Theme())
    assert not any(p.id == "camera" for p in home.panels)
    assert (
        next(p for p in home.panels if p.id == "music.controls").type
        == "audio_controls"
    )
    music = build_screen("music", state, Theme())
    assert {p.id for p in music.panels} == {"music", "music.queue", "music.controls"}


def test_local_volume_remains_available_when_home_assistant_and_spotify_are_offline(monkeypatch):
    def offline(*args):
        raise OSError('Home Assistant unavailable')
    monkeypatch.setattr(audio, 'read', offline)
    monkeypatch.setattr(audio, 'sink_volume', lambda config: 29)
    assert audio.status({'spotify': {'enabled': False}}) == {
        'amplifier': 'unavailable', 'volume_percent': 29, 'volume_status': 'ready',
    }
    monkeypatch.setattr(audio, 'sink_volume', offline)
    monkeypatch.setattr(audio, 'read', lambda config, path: {'state': 'on'})
    assert audio.status(AUDIO_CONFIG) == {'amplifier': 'on', 'volume_status': 'unavailable'}


def test_sink_volume_reads_configured_output(monkeypatch):
    from types import SimpleNamespace
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout='Volume: front-left: 19005 / 29% / -32.26 dB')
    monkeypatch.setattr(audio.subprocess, 'run', run)
    assert audio.sink_volume(AUDIO_CONFIG) == 29
    assert calls[0][0][-2:] == ['get-sink-volume', "demo-output"]
    assert calls[0][1]['check'] and calls[0][1]['timeout'] == 3


@pytest.mark.parametrize('detail', [None, 'music'])
def test_audio_panel_serializes_cached_shared_volume_without_io(monkeypatch, detail):
    state = {'state': 'ready', 'data': {'amplifier': 'on', 'volume_percent': 29, 'volume_status': 'ready'}}
    monkeypatch.setattr(live_screen.content, 'get', lambda name: state)
    monkeypatch.setattr(audio, 'sink_volume', lambda config: pytest.fail('Rendering must not read devices'))
    renderer = object.__new__(live_screen.LiveWidgets)
    renderer.detail = detail
    renderer.music = {'data': {'volume': 100, 'paused': False}}
    panel = Panel(id='music.controls', title='Audio', action_id='music')
    renderer.audio_panel(panel)
    assert panel.data['volume_percent'] == 29
    assert panel.data['volume_status'] == 'ready'
    state['state'] = 'stale'
    renderer.audio_panel(panel)
    assert panel.data['volume_percent'] == 29
    assert panel.data['volume_status'] == 'stale'
    state.update(state='unavailable', data={})
    renderer.audio_panel(panel)
    assert panel.data['volume_percent'] is None
    assert panel.data['volume_status'] == 'unavailable'


@pytest.mark.parametrize('source', ['mpd', 'spotify'])
def test_volume_actions_update_shared_volume_immediately_without_spotify_or_metadata_loss(monkeypatch, source):
    import providers
    from types import SimpleNamespace
    config = {**AUDIO_CONFIG, 'music_source': source, 'spotify': {'enabled': False}}
    monkeypatch.setattr(providers, 'configuration', lambda: config)
    readings = iter([29, 34])
    monkeypatch.setattr(audio, 'sink_volume', lambda config: next(readings))
    monkeypatch.setattr(providers, 'spotify', lambda *args: pytest.fail('Shared volume must not require Spotify'))
    calls = []
    monkeypatch.setattr(providers.subprocess, 'run', lambda args, **kwargs: calls.append(args) or SimpleNamespace(returncode=0))
    cache = providers.Content()
    cache.cache = {
        'audio': {'state': 'ready', 'data': {'amplifier': 'on', 'volume_percent': 29, 'volume_status': 'ready'}},
        'spotify': {'state': 'ready', 'data': {'title': 'Keep Spotify metadata', 'paused': True}},
        'mpd': {'state': 'ready', 'data': {'title': 'Keep MPD metadata', 'paused': True}},
    }
    assert cache.control('volume') == {'volume': 34}
    assert calls[0][-3:] == ['set-sink-volume', "demo-output", '34%']
    assert cache.get('audio')['data'] == {'amplifier': 'on', 'volume_percent': 34, 'volume_status': 'ready'}
    assert cache.get('spotify')['data']['title'] == 'Keep Spotify metadata'
    assert cache.get('mpd')['data']['title'] == 'Keep MPD metadata'
