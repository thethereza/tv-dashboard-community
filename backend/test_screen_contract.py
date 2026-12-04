"""Response fingerprints for the community edition synthetic screens.

Every value in these fixtures is synthetic. The clock and provider cache are
fixed so that the whole JSON response, including omitted/default fields and
privacy filtering, can be compared without network calls or TV interaction.
"""

import copy
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DASHBOARD_TOKEN", "test-only-token")

from fastapi.testclient import TestClient
import pytest
import app as server
import live_screen


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        instant = cls(2026, 11, 14, 21, 0, tzinfo=timezone.utc)
        return (
            instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)
        )


def provider_states(mode):
    state = (
        "stale" if mode == "stale" else "unavailable" if mode == "empty" else "ready"
    )
    news = [
        dict(
            key=f"{i:016x}",
            title=f"Story {i}",
            source="Example News",
            summary="A plain summary",
            url=f"https://example.org/{i}",
            image_url="https://example.org/image.jpg" if i == 0 else "",
            published="2026-11-14",
        )
        for i in range(27)
    ]
    events = [
        dict(
            key=f"{i+100:016x}",
            day="SAT 14",
            time="13:00",
            title=f"Event {i}",
            subtitle="Example",
            calendar="Example",
            start="2026-11-14T13:00:00-08:00",
            location="Somewhere",
            description="Event details",
        )
        for i in range(8)
    ]
    emails = [
        dict(
            key=f"{i+200:016x}",
            message_id=f"message-{i}",
            thread_id=f"thread-{i}",
            date="2026-11-14T13:00:00Z",
            subject="Example subject" if i == 0 else "",
            sender="Sender <example@example.org>",
            brief_summary="Please review",
            detailed_summary="All the synthetic details.",
            extra={"extra field": {"number": 1}},
        )
        for i in range(2)
    ]
    music = dict(
        connected=mode != "disconnected",
        available=True,
        title="Example track",
        artist="Example artist",
        duration=120,
        position=30,
        paused=True,
        can_pause=True,
        can_next=True,
        can_previous=True,
        image_url="/artwork/mpd/example",
        queue=[dict(title="Next track", artist="Next artist", duration="180")],
    )
    data = dict(
        weather=dict(
            temperature="64°",
            unit="F",
            condition="Cloudy",
            icon="cloud",
            location="Example City",
            source="Example forecast",
            forecast=[
                dict(
                    label="NOW", value="64°", icon="cloud", precipitation="20% · 0.01in"
                )
            ],
            weekly=[dict(label="SAT", high="65°", low="55°", icon="rain")],
            conditions=[dict(label="Humidity", value="50%")],
            rain_totals=[dict(label="Next 6h", value="0.1in")],
            rain_source="EXAMPLE RAIN",
            note="Forecast note",
        ),
        news=dict(items=news),
        calendars=dict(
            items=events,
            configured=True,
            feeds=[
                dict(name="Example", ok=True, events=8),
                dict(name="Broken", ok=False, events=0, error="HTTP 401"),
            ],
        ),
        emails=dict(items=emails),
        mpd=music,
        spotify=dict(music, volume=40),
    )
    if mode == "empty":
        data = {name: {} for name in data}
    return {
        name: dict(state=state, data=value, updated="2026-11-14T13:00:00")
        for name, value in data.items()
    }


SCREENS = [
    "home",
    "weather",
    "agenda",
    "email",
    "camera",
    "music",
    "news",
    "html",
    "apps",
    "news:0000000000000000",
    "event:0000000000000064",
    "email:00000000000000c8",
]
CASES = [
    (mode, screen, reveal)
    for mode in ["demo", "mpd", "spotify", "stale", "empty", "disconnected"]
    for screen in SCREENS
    for reveal in (
        [False, True] if screen == "home" or screen.startswith("email") else [False]
    )
]


def render_case(case):
    mode, screen_id, reveal = case
    config = (
        None
        if mode == "demo"
        else dict(
            timezone="America/Los_Angeles",
            weather={"label": "Example City"},
            music_source="spotify" if mode in {"spotify", "disconnected"} else "mpd",
            spotify={"enabled": True, "device_name": "Example speaker"},
            mpd={"enabled": True},
            important_email={"enabled": True},
            calendars={"enabled": True, "feeds": [{"name": "Example"}]},
        )
    )
    states = provider_states(mode)
    # New screen modules may move the clock, but the reference instant stays fixed.
    modules = [server, live_screen]
    try:
        modules.append(importlib.import_module("screens"))
    except ModuleNotFoundError:
        pass
    from contextlib import ExitStack

    with ExitStack() as stack:
        for module in modules:
            stack.enter_context(
                patch.object(module, "datetime", FixedDatetime, create=True)
            )
        stack.enter_context(
            patch.object(server, "configuration", lambda: copy.deepcopy(config))
        )
        stack.enter_context(
            patch.object(live_screen, "configuration", lambda: copy.deepcopy(config))
        )
        stack.enter_context(
            patch.object(
                server.content, "get", lambda name: copy.deepcopy(states.get(name, {"state":"unavailable","data":{}}))
            )
        )
        stack.enter_context(
            patch.dict(server.music_state, paused=False, track=0, volume=40)
        )
        stack.enter_context(patch.dict(os.environ, {"DASHBOARD_BACKGROUND": "solid"}))
        stack.enter_context(
            patch.dict(
                os.environ,
                {
                    key: value
                    for key, value in os.environ.items()
                    if key != "DASHBOARD_SCREEN_FILE"
                },
                clear=True,
            )
        )
        headers = {"Authorization": "Bearer " + server.TOKEN}
        if reveal:
            headers["X-Dashboard-Private"] = "email"
        response = TestClient(server.app).get(
            "/screen", headers=headers, params={"screen_id": screen_id}
        )
        return dict(status=response.status_code, body=response.json())


def case_name(case):
    return "/".join(map(str, case))


def fingerprint(response):
    canonical = json.dumps(
        response, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


BASELINE = Path(__file__).with_name("fixtures") / "screen_contract.json"


@pytest.mark.parametrize("case", CASES, ids=case_name)
def test_screen_response_matches_community_contract(case):
    if case[1] == 'music' and case[0] != 'demo':
        result = render_case(case)
        assert result['status'] == 200
        panels = {panel['id']: panel for panel in result['body']['panels']}
        assert set(panels) == {'music.spotify', 'music.mpd', 'music.queue', 'music.controls'}
        for source in ['spotify', 'mpd']:
            player = panels['music.' + source]
            assert player['type'] == 'music_player'
            assert player['data']['source'] == source
            assert [control['id'] for control in player['data']['controls']] == [
                f'music:control:{source}:previous', f'music:control:{source}:pause',
                f'music:control:{source}:skip', f'music:browse:{source}',
            ]
            assert not player['actions']
        rows = panels['music.controls']['data']['rows']
        assert len(rows) == 1
        assert [button['label'] for button in rows[0]] == ['AMP', 'Vol −', 'Vol +', 'Movie Mode']
        assert panels['music.controls']['height'] == 64
        assert panels['music.queue']['title'] == 'MPD play queue'
        return
    if case[1] == "weather" and case[0] != "demo":
        result = render_case(case)
        assert result["status"] == 200
        panels = result["body"]["panels"]
        assert [p["id"] for p in panels] == ["weather.temperature", "weather.rain", "weather.wind"]
        assert all(p["type"] == "chart" and all(not line["points"] for line in p["data"]["series"]) for p in panels)
        return
    expected = json.loads(BASELINE.read_text())[case_name(case)]
    assert (
        fingerprint(render_case(case)) == expected
    ), f"JSON response changed for {case_name(case)}"


def render_event(kind, custom=False):
    """Cover the WebSocket omission rules as well as HTTP's default fields."""
    from contextlib import ExitStack
    import tempfile

    with ExitStack() as stack:
        for name in ("app", "live_screen", "screens"):
            try:
                module = importlib.import_module(name)
            except ModuleNotFoundError:
                continue
            stack.enter_context(
                patch.object(module, "datetime", FixedDatetime, create=True)
            )
        stack.enter_context(patch.object(server, "configuration", lambda: None))
        stack.enter_context(patch.object(live_screen, "configuration", lambda: None))
        stack.enter_context(
            patch.dict(server.music_state, paused=False, track=0, volume=40)
        )
        stack.enter_context(patch.dict(os.environ, {"DASHBOARD_BACKGROUND": "solid"}))
        if custom:
            directory = stack.enter_context(tempfile.TemporaryDirectory())
            path = Path(directory) / "screen.json"
            path.write_text(
                json.dumps(
                    dict(
                        id="home",
                        title="Custom screen",
                        theme={},
                        panels=[
                            dict(id="custom", title="Custom panel", action_id="custom")
                        ],
                    )
                )
            )
            stack.enter_context(
                patch.dict(os.environ, {"DASHBOARD_SCREEN_FILE": str(path)})
            )
        client = TestClient(server.app)
        headers = {"Authorization": "Bearer " + server.TOKEN}
        document = client.get("/screen", headers=headers).json()
        with client.websocket_connect("/events", headers=headers) as ws:
            response = client.post(
                "/" + kind, headers=headers, json=document if kind == "update" else None
            )
            return dict(status=response.status_code, event=ws.receive_json())


@pytest.mark.parametrize("kind", ["activate", "update"])
@pytest.mark.parametrize("custom", [False, True])
def test_event_response_matches_community_contract(kind, custom):
    expected = json.loads(BASELINE.read_text())[f"event/{kind}/{custom}"]
    assert fingerprint(render_event(kind, custom)) == expected
