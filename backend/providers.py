"""Cached external content; network and DBus calls never run while drawing a screen."""

import concurrent.futures
import copy
from datetime import datetime, date, timedelta, time as dtime
import html
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import feedparser
import icalendar
import recurring_ical_events

try:
    from .integrations import PROVIDER_MODULE, enabled, require
except ImportError:
    from integrations import PROVIDER_MODULE, enabled, require

try:
    from . import city_weather
    from . import weather_timeline
    from . import environment as environment_provider
    from . import music_sources
    from .important_emails import emails
except ImportError:
    import city_weather
    import weather_timeline
    import environment as environment_provider
    import music_sources
    from important_emails import emails

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(
    os.environ.get("DASHBOARD_CONTENT_CONFIG", ROOT / ".runtime/content.json")
)


def configuration():
    if not CONFIG.exists():
        return None
    return json.loads(CONFIG.read_text())


def feed_config(config, name):
    section = config.get(name, {})
    return section.get("feeds", []) if isinstance(section, dict) else section


def fetch(url):
    if url.startswith("webcal://"):
        url = "https://" + url[9:]
    if urlparse(url).scheme not in {"http", "https"}:
        raise ValueError("Only HTTP(S) feeds are supported")
    with urlopen(
        Request(url, headers={"User-Agent": "TV-Dashboard/1.0"}), timeout=12
    ) as response:
        body = response.read(4_000_001)
    if len(body) > 4_000_000:
        raise ValueError("Feed exceeds 4 MB")
    return body


def plain(text, limit=450):
    return html.unescape(re.sub("<[^>]+>", " ", str(text))).strip()[:limit]


def icon(code, is_day=True):
    if code in (0, 1):
        return "sun" if is_day else "moon"
    if code in (2, 3, 45, 48):
        return "cloud"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    return "rain"


def condition(code):
    return {
        0: "Clear",
        1: "Mostly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Freezing fog",
        51: "Light drizzle",
        53: "Drizzle",
        55: "Heavy drizzle",
        61: "Light rain",
        63: "Rain",
        65: "Heavy rain",
        71: "Light snow",
        73: "Snow",
        75: "Heavy snow",
        80: "Rain showers",
        81: "Rain showers",
        82: "Heavy showers",
        95: "Thunderstorm",
    }.get(code, "Mixed conditions")


def temp(value):
    return "—" if value is None else f"{round(value)}°"


def weather(config):
    c = config["weather"]
    if c.get("provider") == "nws":
        try:
            from .nws_weather import weather as nws
        except ImportError:
            from nws_weather import weather as nws
        result = nws(config)
        if c.get("rainfall_provider") == "met":
            try:
                try:
                    from .rainfall import add_rainfall
                except ImportError:
                    from rainfall import add_rainfall
                result = add_rainfall(result, config)
            except Exception:
                result["note"] += " MET rainfall data are currently unavailable."
        return result
    if c.get("latitude") is None or c.get("longitude") is None:
        return {"setup": True, "label": "Set your weather location"}
    params = dict(
        latitude=c["latitude"],
        longitude=c["longitude"],
        timezone=config.get("timezone", "auto"),
        temperature_unit=c.get("unit", "celsius"),
        forecast_days=7,
        current="temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day,wind_speed_10m",
        hourly="temperature_2m,precipitation_probability,precipitation,weather_code,is_day",
        daily="weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset",
    )
    raw = json.loads(
        fetch("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
    )
    current = raw["current"]
    hours = raw["hourly"]
    daily = raw["daily"]
    now = datetime.fromisoformat(current["time"])
    indices = [
        i
        for i, t in enumerate(hours["time"])
        if datetime.fromisoformat(t) >= now.replace(minute=0, second=0)
    ][:6]
    forecast = []
    for n, i in enumerate(indices[:5]):
        chance = hours["precipitation_probability"][i]
        amount = hours["precipitation"][i]
        forecast.append(
            dict(
                label="NOW" if n == 0 else hours["time"][i][-5:],
                value=temp(hours["temperature_2m"][i]),
                icon=icon(hours["weather_code"][i], hours["is_day"][i]),
                precipitation=(
                    f"{chance}% · {amount:g}mm"
                    if chance is not None and amount is not None
                    else "—"
                ),
            )
        )
    return dict(
        temperature=temp(current["temperature_2m"]),
        unit="F" if c.get("unit") == "fahrenheit" else "C",
        condition=condition(current["weather_code"]),
        icon=icon(current["weather_code"], current["is_day"]),
        location=c.get("label", "Local weather"),
        forecast=forecast,
        screensaver_hours=[
            dict(time=hours["time"][i], temperature=hours["temperature_2m"][i],
                 rain=hours["precipitation_probability"][i])
            for i in indices
        ],
        weekly=[
            dict(
                label=datetime.fromisoformat(t).strftime("%a").upper(),
                high=temp(daily["temperature_2m_max"][i]),
                low=temp(daily["temperature_2m_min"][i]),
                icon=icon(daily["weather_code"][i]),
            )
            for i, t in enumerate(daily["time"])
        ],
        conditions=[
            dict(label=k, value=v)
            for k, v in [
                ("Feels like", temp(current["apparent_temperature"])),
                ("Humidity", str(current["relative_humidity_2m"]) + "%"),
                ("Wind", str(current["wind_speed_10m"]) + " km/h"),
                ("Sunset", daily["sunset"][0][-5:]),
            ]
        ],
        observed=current["time"],
        source="Open-Meteo",
    )


def parse_news(body, name):
    feed = feedparser.parse(body)
    if feed.bozo and not feed.entries:
        raise ValueError("Invalid news feed")
    rows = []
    for entry in feed.entries[:25]:
        link = entry.get("link", "")
        if urlparse(link).scheme not in {"http", "https"}:
            continue
        images = entry.get("media_thumbnail", []) + entry.get("media_content", [])
        image = next(
            (
                i.get("url", "")
                for i in images
                if urlparse(i.get("url", "")).scheme == "https"
            ),
            "",
        )
        rows.append(
            dict(
                key=hashlib.sha256(link.encode()).hexdigest()[:16],
                title=plain(entry.get("title", ""), 180),
                source=name,
                summary=plain(entry.get("summary", "")),
                url=link,
                image_url=image,
                published=entry.get("published", ""),
            )
        )
    return rows


def news(config):
    feeds = []
    errors = []
    for c in feed_config(config, "news"):
        try:
            feeds.append(parse_news(fetch(c["url"]), c["name"]))
        except Exception:
            errors.append(c["name"])
    rows = []
    seen = set()
    for i in range(25):
        for feed in feeds:
            if i < len(feed) and feed[i]["title"] not in seen:
                rows.append(feed[i])
                seen.add(feed[i]["title"])
    if not rows:
        raise ValueError("News unavailable")
    return dict(items=rows[:25], warning="Some feeds unavailable" if errors else "")


def parse_calendar(body, name, zone, now):
    cal = icalendar.Calendar.from_ical(body)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=7)
    rows = []
    for event in recurring_ical_events.of(cal).between(start, end):
        if str(event.get("STATUS", "")).upper() == "CANCELLED":
            continue
        value = event["DTSTART"].dt
        all_day = not isinstance(value, datetime)
        at = (
            datetime.combine(value, dtime.min, tzinfo=zone)
            if all_day
            else (
                value.replace(tzinfo=zone)
                if value.tzinfo is None
                else value.astimezone(zone)
            )
        )
        finish = event.get("DTEND")
        finish = (
            finish.dt
            if finish is not None
            else (value + timedelta(days=1) if all_day else value)
        )
        until = (
            datetime.combine(finish, dtime.min, tzinfo=zone)
            if not isinstance(finish, datetime)
            else (
                finish.replace(tzinfo=zone)
                if finish.tzinfo is None
                else finish.astimezone(zone)
            )
        )
        if until < now and at < now:
            continue
        rows.append(
            dict(
                key=hashlib.sha256(
                    (
                        name + "|" + at.isoformat() + "|" + str(event.get("UID", ""))
                    ).encode()
                ).hexdigest()[:16],
                day=at.strftime("%a %d").upper(),
                time="ALL DAY" if all_day else at.strftime("%H:%M"),
                title=str(event.get("SUMMARY", "Untitled event")),
                subtitle=name,
                calendar=name,
                start=at.isoformat(),
                location=str(event.get("LOCATION", "")),
                description=plain(event.get("DESCRIPTION", ""), 1200),
            )
        )
    return rows


def calendars(config):
    zone = ZoneInfo(config.get("timezone", "UTC"))
    now = datetime.now(zone)
    rows = []
    failed = []
    statuses = []
    for c in feed_config(config, "calendars"):
        try:
            entries = parse_calendar(fetch(c["url"]), c["name"], zone, now)
            rows += entries
            statuses.append(dict(name=c["name"], ok=True, events=len(entries)))
        except Exception as exc:
            failed.append(c["name"])
            statuses.append(
                dict(
                    name=c["name"],
                    ok=False,
                    events=0,
                    error=(
                        "HTTP " + str(exc.code)
                        if hasattr(exc, "code")
                        else "Feed unavailable"
                    ),
                )
            )
    rows.sort(key=lambda x: x["start"])
    return dict(
        feeds=statuses,
        items=rows[:100],
        configured=bool(feed_config(config, "calendars")),
        warning="Some calendars unavailable" if failed else "",
    )


def spotify(config, command="status"):
    c = config.get("spotify", {})
    if not c.get("enabled"):
        return {"connected": False, "available": False}
    env = os.environ.copy()
    if c.get("bus"):
        env["DBUS_SESSION_BUS_ADDRESS"] = c["bus"]
    args = ["/usr/bin/python3", "-", command]
    result = subprocess.run(
        args,
        env=env,
        input=(ROOT / "tools/spotify_bridge.py").read_text(),
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode:
        raise RuntimeError("Spotify bridge unavailable")
    value = json.loads(result.stdout)
    try:
        value["volume"] = audio_controls.sink_volume(config)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        value["volume"] = None
    return value


def spotify_action(config, command):
    if command in {"volume", "volume_down"}:
        current = audio_controls.sink_volume(config)
        value = max(0, min(100, current + (5 if command == "volume" else -5)))
        audio_controls.pactl(config, "set-sink-volume", percent=str(value) + "%")
        return {'volume': audio_controls.sink_volume(config)}
    require(config, 'spotify')
    if command in {'pause', 'skip', 'previous'} and (ROOT / '.runtime/spotify-tokens.json').exists():
        try:
            from .spotify_browse import perform, state
        except ImportError:
            from spotify_browse import perform, state
        perform(state(), 'library:' + command, config)
        return spotify(config)
    try:
        from . import playback
    except ImportError:
        import playback
    with playback.lock:
        status = spotify(config)
        starts = command == 'transfer' or (command == 'pause' and status.get('paused', True))
        with playback.starting(config, 'spotify', enabled=starts):
            return spotify(config, command)


try:
    from . import audio_controls
except ImportError:
    import audio_controls


class Content:
    """Thread-safe provider cache shared by screen requests and the refresh loop.

    Raw provider records stay at this adapter boundary. LiveWidgets converts
    them to authored protocol/widget objects before the API returns a screen.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}
        self.next = {}
        self.signature = None

    def get(self, name):
        """Return a detached snapshot so screen assembly cannot mutate the cache."""
        with self.lock:
            return copy.deepcopy(self.cache.get(name, {"state": "loading", "data": {}}))

    def active_music_source(self, config):
        """Follow actual playback; browsing preference is only an idle fallback."""
        preferred = config.get('music_source', 'spotify')
        if preferred not in {'mpd', 'spotify'}:
            preferred = 'spotify'
        sources = [preferred, 'mpd' if preferred == 'spotify' else 'spotify']
        snapshots = {source: self.get(source) for source in sources}
        # A failed provider retains old metadata, so fresh playback takes
        # precedence over a stale snapshot that still claims to be playing.
        for state in ('ready', 'stale'):
            for source in sources:
                snapshot = snapshots[source]
                data = snapshot['data']
                if (snapshot.get('state') == state and data.get('connected')
                        and data.get('paused') is False):
                    return source
        return preferred

    def mark_paused(self, source):
        """Immediately freeze a confirmed handoff while provider polling catches up."""
        with self.lock:
            if source in self.cache:
                self.cache[source]['data']['paused'] = True
                self.cache[source]['updated'] = datetime.now().isoformat()

    def refresh_one(self, name, config):
        """Retain the last useful data on failure without leaking private URLs."""
        if not enabled(config, PROVIDER_MODULE.get(name, name)) and not (name == "audio" and enabled(config, "audio_output")):
            with self.lock:
                self.cache.pop(name, None)
            return
        fn = {
            "audio": audio_controls.status,
            "environment": environment_provider.environment,
            "sensor_readings": environment_provider.sensor_readings,
            "sensor_history": environment_provider.sensor_history,
            "weather_history": environment_provider.history,
            "weather_observations": city_weather.observations,
            "weather_rain_history": environment_provider.rain_history,
            "weather_gusts": weather_timeline.gusts,
            "weather": weather,
            "news": news,
            "calendars": calendars,
            "spotify": spotify,
            "mpd": music_sources.mpd,
            "emails": emails,
        }[name]
        try:
            data = fn(config)
            with self.lock:
                self.cache[name] = dict(
                    state="ready", data=data, updated=datetime.now().isoformat()
                )
        except Exception:
            with self.lock:
                previous = self.cache.get(name, {})
                self.cache[name] = dict(
                    state="stale" if previous.get("data") else "unavailable",
                    data=previous.get("data", {}),
                    updated=previous.get("updated", ""),
                )

    def refresh(self):
        """Refresh only due providers; configuration edits reset their deadlines."""
        config = configuration()
        if config is None:
            return
        signature = hashlib.sha256(
            json.dumps(config, sort_keys=True).encode()
        ).hexdigest()
        if signature != self.signature:
            self.next = {}
            self.signature = signature
        periods = {
            "audio": 5,
            "environment": 5,
            "sensor_readings": 5,
            "sensor_history": 300,
            "weather_history": 300,
            "weather_observations": 600,
            "weather_rain_history": 300,
            "weather_gusts": 600,
            "weather": 600,
            "news": 900,
            "calendars": 300,
            "spotify": 1,
            "mpd": 1,
            "emails": 5,
        }
        due = [name for name in periods if time.monotonic() >= self.next.get(name, 0)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda name: self.refresh_one(name, config), due))
        for name in due:
            self.next[name] = time.monotonic() + periods[name]

    def control(self, command, source=None):
        """Send a music action and refresh the relevant cached state.

        Volume follows the shared sink policy, even when MPD is selected.
        """
        config = configuration()
        source = source or self.active_music_source(config)
        if source not in {'mpd', 'spotify'}:
            raise ValueError('Unknown music source')
        if command in {"volume", "volume_down"} or source == "spotify":
            data = spotify_action(config, command)
        else:
            data = music_sources.control(config, source, command)
        if command in {"volume", "volume_down"}:
            with self.lock:
                if "spotify" in self.cache:
                    self.cache["spotify"]["data"]["volume"] = data.get("volume")
                audio = self.cache.setdefault('audio', {'state': 'ready', 'data': {}})
                audio['data'].update(volume_percent=data['volume'], volume_status='ready')
        else:
            with self.lock:
                self.cache[source] = dict(
                    state="ready", data=data, updated=datetime.now().isoformat()
                )
        if command not in {'volume', 'volume_down'}:
            self.refresh_one('mpd' if source == 'spotify' else 'spotify', config)
        return data


content = Content()
