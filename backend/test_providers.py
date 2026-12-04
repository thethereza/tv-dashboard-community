from datetime import datetime
from zoneinfo import ZoneInfo

try:
    from . import providers
except ImportError:
    import providers


def test_ical_recurring_exceptions_all_day_and_timezone():
    body = b"""BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
UID:recur\r
DTSTART:20261113T180000Z\r
DTEND:20261113T190000Z\r
RRULE:FREQ=DAILY;COUNT=3\r
EXDATE:20261114T180000Z\r
SUMMARY:Standup\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:all-day\r
DTSTART;VALUE=DATE:20261114\r
DTEND;VALUE=DATE:20261115\r
SUMMARY:Holiday\r
END:VEVENT\r
END:VCALENDAR\r
"""
    zone = ZoneInfo("America/Los_Angeles")
    rows = providers.parse_calendar(
        body, "Work", zone, datetime(2026, 11, 13, 8, tzinfo=zone)
    )
    assert len(rows) == 3
    timed = [r for r in rows if r["title"] == "Standup"]
    assert [r["time"] for r in timed] == ["10:00", "10:00"]
    assert [r["day"] for r in timed] == ["FRI 13", "SUN 15"]
    assert next(r for r in rows if r["title"] == "Holiday")["time"] == "ALL DAY"


def test_rss_optional_image_and_safe_plain_summary():
    body = b"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><title>News</title><item><title>A &amp; B</title><link>https://example.org/1</link><description>&lt;p&gt;A story&lt;/p&gt;</description><media:thumbnail url="https://example.org/image.jpg"/></item><item><title>No image</title><link>https://example.org/2</link></item></channel></rss>"""
    rows = providers.parse_news(body, "Publisher")
    assert rows[0]["title"] == "A & B" and rows[0]["summary"] == "A story"
    assert rows[0]["image_url"].endswith("image.jpg")
    assert rows[1]["image_url"] == ""


def test_cached_content_survives_provider_failure(monkeypatch):
    cache = providers.Content()
    monkeypatch.setattr(
        providers, "news", lambda c: {"items": [{"title": "Known story"}]}
    )
    cache.refresh_one("news", {"news": {"enabled": True}})

    def fail(c):
        raise OSError("private-url-must-not-leak")

    monkeypatch.setattr(providers, "news", fail)
    cache.refresh_one("news", {"news": {"enabled": True}})
    state = cache.get("news")
    assert (
        state["state"] == "stale"
        and state["data"]["items"][0]["title"] == "Known story"
    )
    assert "private-url" not in str(state)


def test_weather_uses_current_hour_and_actual_conditions(monkeypatch):
    import json

    raw = {
        "current": {
            "time": "2026-11-13T18:15",
            "temperature_2m": 8,
            "weather_code": 63,
            "is_day": 0,
            "apparent_temperature": 6,
            "relative_humidity_2m": 85,
            "wind_speed_10m": 12,
        },
        "hourly": {
            "time": ["2026-11-13T17:00", "2026-11-13T18:00", "2026-11-13T19:00"],
            "temperature_2m": [10, 8, 7],
            "weather_code": [3, 63, 61],
            "is_day": [0, 0, 0],
            "precipitation_probability": [20, 80, 60],
            "precipitation": [0, 2.5, 1],
        },
        "daily": {
            "time": ["2026-11-13"],
            "temperature_2m_max": [12],
            "temperature_2m_min": [5],
            "weather_code": [63],
            "sunset": ["2026-11-13T16:50"],
        },
    }
    monkeypatch.setattr(providers, "fetch", lambda url: json.dumps(raw).encode())
    result = providers.weather(
        {"weather": {"latitude": 1, "longitude": 2}, "timezone": "America/Los_Angeles"}
    )
    assert result["condition"] == "Rain" and result["icon"] == "rain"
    assert result["forecast"][0]["value"] == "8°"
    assert result["forecast"][0]["precipitation"] == "80% · 2.5mm"


def test_calendar_reports_failed_feed_without_hiding_working_calendar(monkeypatch):
    from urllib.error import HTTPError

    def fetch(url):
        if url == "private-broken":
            raise HTTPError(url, 401, "Unauthorized", {}, None)
        return b"valid"

    monkeypatch.setattr(providers, "fetch", fetch)
    monkeypatch.setattr(
        providers,
        "parse_calendar",
        lambda *args: [{"start": "2026-11-14T10:00:00", "title": "Event"}],
    )
    result = providers.calendars(
        {
            "calendars": [
                {"name": "Working", "url": "working"},
                {"name": "Broken", "url": "private-broken"},
            ]
        }
    )
    assert len(result["items"]) == 1
    assert result["feeds"][1] == {
        "name": "Broken",
        "ok": False,
        "events": 0,
        "error": "HTTP 401",
    }
    assert "private-broken" not in str(result)


def test_mpd_status_queue_and_pause_resume(monkeypatch):
    try:
        from . import music_sources
    except ImportError:
        import music_sources
    try:
        from . import artwork
    except ImportError:
        import artwork
    monkeypatch.setattr(artwork, "artwork_url", lambda *a: "")
    calls = []

    def command(config, request):
        calls.append(request)
        if request == "status":
            return [
                ("state", "pause"),
                ("song", "0"),
                ("playlistlength", "2"),
                ("elapsed", "30"),
                ("duration", "120"),
            ]
        if request == "currentsong":
            return [("file", "a.flac"), ("title", "Track A"), ("artist", "Artist A")]
        if request.startswith("playlistinfo"):
            return [("file", "b.flac"), ("title", "Track B"), ("duration", "180")]
        return []

    monkeypatch.setattr(music_sources, "mpd_command", command)
    value = music_sources.control({}, "mpd", "pause")
    assert "pause 0" in calls
    assert value["title"] == "Track A" and value["queue"][0]["title"] == "Track B"


def test_rainfall_matches_timezone_interval_and_preserves_small_amounts(monkeypatch):
    try:
        from . import rainfall
    except ImportError:
        import rainfall
    from datetime import timezone, timedelta

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    raw = {
        "properties": {
            "meta": {"updated_at": now.isoformat()},
            "timeseries": [
                {
                    "time": (now + timedelta(hours=i)).isoformat(),
                    "data": {
                        "next_1_hours": {"details": {"precipitation_amount": 0.1}}
                    },
                }
                for i in range(24)
            ],
        }
    }
    monkeypatch.setattr(rainfall, "forecast", lambda config: raw)
    start = now.astimezone(ZoneInfo("America/Los_Angeles")).isoformat()
    value = rainfall.add_rainfall(
        {"forecast": [{"start_time": start, "precipitation": "80% · —"}]},
        {"timezone": "America/Los_Angeles", "weather": {"unit": "fahrenheit"}},
    )
    assert value["forecast"][0]["precipitation"] == "80% · <0.01in"
    assert value["rain_totals"][1]["value"] == "0.09in"


def test_news_loads_25_and_refreshes_at_15_minutes(monkeypatch):
    feeds = {
        str(n): [
            dict(title=f"{n} story {i}", url=f"https://example.org/{n}/{i}")
            for i in range(25)
        ]
        for n in range(2)
    }
    monkeypatch.setattr(providers, "fetch", lambda url: url)
    monkeypatch.setattr(providers, "parse_news", lambda body, name: feeds[body])
    result = providers.news(
        {"news": [{"name": str(n), "url": str(n)} for n in range(2)]}
    )
    assert len(result["items"]) == 25
    assert (
        result["items"][0]["title"] == "0 story 0"
        and result["items"][1]["title"] == "1 story 0"
    )
    cache = providers.Content()
    clock = [100.0]
    calls = []
    monkeypatch.setattr(providers, "configuration", lambda: {"news": []})
    monkeypatch.setattr(providers.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cache, "refresh_one", lambda name, config: calls.append(name))
    cache.refresh()
    assert calls.count("news") == 1
    clock[0] = 999.0
    cache.refresh()
    assert calls.count("news") == 1
    clock[0] = 1000.0
    cache.refresh()
    assert calls.count("news") == 2
