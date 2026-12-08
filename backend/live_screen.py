"""Apply cached provider data to typed native screens.

Provider dictionaries are an adapter boundary: the network parsers retain their
existing return values. Everything authored for the TV is a Screen, Panel,
PanelAction, or widget-content object. Rendering never performs network I/O.
"""

from datetime import datetime
import json
from zoneinfo import ZoneInfo

try:
    from .providers import content, configuration
    from .environment import trend_entities
    from .protocol import Panel, PanelAction, Screen
    from .widgets import (
        EmailDetailContent,
        Fact,
        FactsContent,
        ListContent,
        ListItem,
        MusicContent,
        NewsContent,
        QueueTrack,
        SourceChoice,
        WeatherContent,
        WidgetContent,
    )
except ImportError:
    from providers import content, configuration
    from environment import trend_entities
    from protocol import Panel, PanelAction, Screen
    from widgets import (
        EmailDetailContent,
        Fact,
        FactsContent,
        ListContent,
        ListItem,
        MusicContent,
        NewsContent,
        QueueTrack,
        SourceChoice,
        WeatherContent,
        WidgetContent,
    )


def duration(value) -> str:
    """Format a provider's duration/position in seconds for the TV."""
    seconds = int(value or 0)
    return f"{seconds // 60}:{seconds % 60:02d}"


class LiveWidgets:
    """Populate one document using detached cached provider snapshots."""

    def __init__(self, config: dict, detail: str | None):
        self.config = config
        self.detail = detail
        self.weather = content.get("weather")
        self.news = content.get("news")
        self.calendar = content.get("calendars")
        self.music_source = content.active_music_source(config)
        self.music = content.get(self.music_source)

    def apply(self, document: Screen) -> Screen:
        now = datetime.now(ZoneInfo(self.config.get("timezone", "UTC")))
        document.clock = now.strftime("%I:%M").lstrip("0")
        document.badge = "LIVE SOURCES · SOME SETUP PENDING"
        document.subtitle = (
            now.strftime("%A, %B %d")
            + " · "
            + self.config.get("weather", {}).get("label", "Home")
        )
        if self.detail == 'music':
            document.subtitle = 'Spotify + MPD · One source at a time'
            document.panels = [
                Panel(id='music.spotify', title='Spotify', type='music_player', action_id='music', span=3, height=180),
                Panel(id='music.mpd', title='MPD', type='music_player', action_id='music', span=3, height=180),
                Panel(id='music.queue', title='MPD play queue', type='music_queue', action_id='music', span=3, height=440),
                Panel(id='music.controls', title='Room audio', type='audio_controls', action_id='music', span=6, height=64),
            ]
        renderers = {
            "weather": self.weather_panel,
            "weather.conditions": self.weather_conditions,
            "weather.forecast": self.forecast_source,
            "news": self.news_panel,
            "news.article": self.hide_sample_article,
            "agenda": self.calendar_panel,
            "email": self.email_panel,
            "music": self.music_panel,
            "music.spotify": lambda panel: self.player_panel(panel, 'spotify'),
            "music.mpd": lambda panel: self.player_panel(panel, 'mpd'),
            "music.queue": self.music_queue,
            "music.controls": self.audio_panel,
        }
        for panel in document.panels:
            render = renderers.get(panel.id)
            if render is not None:
                render(panel)
        if document.id == "home":
            keys = list(trend_entities(self.config))
            if keys:
                readings = content.get("sensor_readings")
                history = content.get("sensor_history")
                document.panels.append(Panel(
                    id="sensors", type="sensor_trends", title="Home Assistant",
                    action_id="", region="rail", height=108, data={
                        "sensor_keys": keys,
                        "sensor_readings": readings["data"],
                        "sensor_history": history["data"],
                        "sensor_history_status": history["state"],
                    },
                ))
        if self.detail == "weather":
            self.weather_charts(document)
        return document

    def weather_panel(self, panel: Panel) -> None:
        weather = self.weather["data"]
        panel.temperature = weather.get("temperature", "—")
        panel.title = "Weather"
        panel.data["environment"] = content.get("environment")["data"]
        panel.data["environment_status"] = content.get("environment")["state"]
        condition = weather.get(
            "condition", weather.get("label", "Weather " + self.weather["state"])
        )
        if self.weather["state"] == "stale":
            condition += " · STALE"
        # Keep template options such as compact/expanded when updating live data.
        panel.update_content(
            WeatherContent(
                condition=condition,
                unit=weather.get("unit", ""),
                forecast=weather.get("forecast", []),
                weekly=weather.get("weekly", []),
                icon=weather.get("icon", "cloud"),
                source=weather.get("source", "Open-Meteo"),
                location=weather.get("location", ""),
                updated=self.weather.get("updated", ""),
                status=self.weather["state"],
                rain_source=weather.get("rain_source", "RAIN · CHANCE / AMOUNT"),
            )
        )

    def weather_charts(self, document):
        try:
            from .weather_timeline import panels
        except ImportError:
            from weather_timeline import panels
        weather = dict(self.weather["data"])
        weather["timezone"] = self.config.get("timezone", "UTC")
        weather["gust_chart"] = content.get("weather_gusts")["data"].get("points", [])
        observed = dict(content.get("weather_observations")["data"])
        rain = content.get("weather_rain_history")
        observed["rain"] = rain["data"].get("points", [])
        observed["rain_source"] = rain["data"].get(
            "source", "Past rainfall unavailable"
        ) + (" · STALE" if rain["state"] == "stale" else "")
        document.panels = panels(
            weather, content.get("weather_history")["data"], observed
        )

    def weather_conditions(self, panel: Panel) -> None:
        panel.set_content(
            FactsContent(items=self.weather["data"].get("conditions", []))
        )

    def forecast_source(self, panel: Panel) -> None:
        weather = self.weather["data"]
        panel.type = "article"
        panel.title = "Forecast source"
        totals = "\n".join(
            total["label"] + ": " + total["value"]
            for total in weather.get("rain_totals", [])
        )
        panel.body = (
            weather.get("source", "Weather")
            + " · "
            + weather.get("location", "Choose your weather location")
            + "\nUpdated: "
            + self.weather.get("updated", "Not yet available")
            + "\n"
            + totals
            + "\n"
            + weather.get(
                "note",
                "Forecasts are model estimates. Rain shows hourly probability and amount.",
            )
        )

    def news_panel(self, panel: Panel) -> None:
        rows = self.news["data"].get("items", [])
        panel.update_content(
            NewsContent(
                briefings=rows[:25],
                count=str(len(rows)),
                auto_scroll=True,
                scroll_seconds=8,
                status=self.news["state"],
            )
        )
        if self.detail:
            panel.type = "list"
            panel.span = 6
            panel.height = 360
            panel.title = "News briefings"
            panel.set_content(
                ListContent(
                    items=[
                        ListItem.from_row(
                            row, action_id="news:" + row["key"], subtitle=row["source"]
                        )
                        for row in rows[:25]
                    ],
                    empty="News " + self.news["state"],
                    status=self.news["state"],
                )
            )
        elif not rows:
            panel.update_content(
                NewsContent(
                    briefings=[
                        ListItem(title="News " + self.news["state"], source="RSS FEEDS")
                    ]
                )
            )
        if self.news["state"] == "stale":
            panel.title = "News · cached"

    @staticmethod
    def hide_sample_article(panel: Panel) -> None:
        panel.visible = False

    def calendar_empty_message(self, expanded: bool) -> str:
        if self.calendar["state"] in {"loading", "unavailable"}:
            return "Calendar feeds " + self.calendar["state"]
        configured = self.calendar["data"].get(
            "configured", bool(self.config.get("calendars"))
        )
        if not configured:
            return "Connect your calendars"
        return "No upcoming events" if expanded else "No events in the next 7 days"

    def calendar_panel(self, panel: Panel) -> None:
        rows = self.calendar["data"].get("items", [])
        feeds = self.calendar["data"].get("feeds", [])
        count = (
            "FEED NEEDS ATTENTION"
            if any(not feed["ok"] for feed in feeds)
            else str(len(rows)) + " EVENTS"
        )
        panel.set_content(
            ListContent(
                week=True,
                items=rows[:7],
                row_height=16,
                count=count,
                empty=self.calendar_empty_message(expanded=False),
                status=self.calendar["state"],
            )
        )
        if not self.detail:
            return
        panel.type = "list"
        panel.height = 360
        panel.span = 6
        # Connection rows explain partial calendar failures without hiding events.
        feed_rows = [
            ListItem(
                title=feed["name"]
                + (
                    " · connected"
                    if feed["ok"]
                    else " · " + feed.get("error", "Unavailable")
                ),
                subtitle=(
                    str(feed["events"]) + " upcoming events"
                    if feed["ok"]
                    else "Update this calendar subscription"
                ),
                action_id="agenda",
            )
            for feed in feeds
        ]
        event_rows = [
            ListItem.from_row(
                row,
                action_id="event:" + row["key"],
                subtitle=row["day"] + " · " + row["time"] + " · " + row["calendar"],
            )
            for row in rows
        ]
        panel.set_content(
            ListContent(
                items=feed_rows + event_rows,
                empty=self.calendar_empty_message(expanded=True),
            )
        )

    def email_panel(self, panel: Panel) -> None:
        state = content.get("emails")
        rows = state["data"].get("items", [])
        panel.title = "Needs attention"
        panel.set_content(
            ListContent(
                rail=True,
                count=str(len(rows)),
                items=[
                    ListItem(
                        key=row["key"],
                        title=row["subject"] or "(No subject)",
                        subtitle=row["brief_summary"],
                        action_id="email:" + row["key"],
                    )
                    for row in rows
                ],
                visible_rows=12,
                status=state["state"],
                empty=(
                    "No actionable emails"
                    if state["state"] == "ready"
                    else "Email feed " + state["state"]
                ),
            )
        )
        if self.detail:
            panel.type = "list"
            panel.span = 6
            panel.height = 430
            panel.update_content(
                WidgetContent(
                    dense=True,
                    row_height=27,
                    row_spacing=3,
                    title_size=11,
                    summary_size=9,
                )
            )
        if state["state"] == "stale":
            panel.title = "Needs attention · cached"

    def music_panel(self, panel: Panel) -> None:
        source = self.music_source
        label = {"spotify": "Spotify", "mpd": "MPD"}[source]
        music = self.music["data"]
        queue = music.get("queue", [])
        current_position = next(
            (t.get("position", -1) for t in queue if t.get("current")), -1
        )
        upcoming = [t for t in queue if t.get("position", 0) > current_position]
        connected = music.get("connected", False)
        artist = (
            music.get(
                "artist",
                "Select "
                + self.config.get("spotify", {}).get("device_name", "spotifyd")
                + " in Spotify",
            )
            if source == "spotify"
            else music.get("artist", label + " unavailable")
        )
        volume = music.get("volume", content.get("spotify")["data"].get("volume", "—"))
        panel.set_content(
            MusicContent(
                compact=not bool(self.detail),
                title=music.get(
                    "title", "Connect Spotify" if source == "spotify" else label
                ),
                artist=artist,
                compact_artist=artist,
                source=(
                    label.upper()
                    + " · "
                    + ("PAUSED" if music.get("paused") else "PLAYING")
                    if connected
                    else label.upper() + " · NOT ACTIVE"
                ),
                progress=min(
                    1, music.get("position", 0) / max(1, music.get("duration", 0))
                ),
                position=duration(music.get("position"))
                + " / "
                + duration(music.get("duration")),
                compact_position=duration(music.get("position"))
                + " · "
                + str(volume)
                + "%",
                queue=[
                    QueueTrack.from_row(
                        track, duration=duration(float(track.get("duration") or 0))
                    )
                    for track in upcoming[:3]
                ],
                queue_note=(
                    "Queue unavailable for this source"
                    if source != "spotify"
                    else "Connect a Spotify account to show the queue"
                ),
                expanded=bool(self.detail),
                status=self.music["state"],
                source_label=label,
                sources=[
                    SourceChoice(id="source:" + key, label=name, selected=key == source)
                    for key, name in [("mpd", "MPD"), ("spotify", "Spotify")]
                ],
                browse_action="music:browse",
                browse_label="Browse " + label,
                browse_choices=[
                    {"label": "Browse MPD", "action_id": "music:browse:mpd"},
                    {"label": "Browse Spotify", "action_id": "music:browse:spotify"},
                ],
            )
        )
        image_url = music.get("image_url", "")
        panel.image_url = (
            image_url
            if image_url.startswith(("https://", "http://", "/artwork/"))
            else ""
        )
        panel.actions = []
        if self.detail and music.get("can_previous"):
            panel.actions.append(
                PanelAction(id="previous", label="Previous", glyph="‹‹")
            )
        if connected:
            if music.get("can_pause"):
                panel.actions.append(
                    PanelAction(
                        id="pause",
                        label="Play / Pause",
                        glyph="▶" if music.get("paused") else "Ⅱ",
                    )
                )
            if music.get("can_next"):
                panel.actions.append(PanelAction(id="skip", label="Next", glyph="››"))
            if self.detail:
                panel.actions.append(
                    PanelAction(id="volume_down", label="Volume down", glyph="−")
                )
            panel.actions.append(
                PanelAction(id="volume", label="Volume up", glyph="＋")
            )
        elif source == "spotify" and music.get("available"):
            panel.actions = [
                PanelAction(id="transfer", label="Use this Spotify device", glyph="▶")
            ]
        panel.data.update(
            position_seconds=music.get("position", 0),
            duration_seconds=music.get("duration", 0),
            playing=bool(connected and not music.get("paused")),
            sampled_at=self.music.get("updated", ""),
        )
        if self.detail:
            panel.height = 260
        if not self.detail:
            panel.actions = []

    def audio_panel(self, panel: Panel) -> None:
        audio = content.get("audio")
        state = (
            audio["data"].get("amplifier", "unknown")
            if audio["state"] == "ready"
            else "unavailable"
        )
        power = "AMP"
        panel.type = "audio_controls"
        panel.title = "Audio controls"
        panel.set_content(
            WidgetContent(
                amplifier=state,
                volume_percent=audio['data'].get('volume_percent'),
                volume_status=('stale' if audio['state'] == 'stale' else
                               audio['data'].get('volume_status', 'unavailable')),
                rows=[
                    [
                        dict(id="previous", label="Previous", glyph="≪"),
                        dict(
                            id="pause",
                            label="Play / Pause",
                            glyph=(
                                "▶" if self.music["data"].get("paused", True) else "Ⅱ"
                            ),
                        ),
                        dict(id="skip", label="Next", glyph="≫"),
                    ],
                    [
                        dict(
                            id="audio:amp-off" if state == "on" else "audio:amp-on",
                            label=power,
                            enabled=state in {"on", "off"},
                            selected=state == "on",
                        ),
                        dict(id="volume_down", label="Vol −"),
                        dict(id="volume", label="Vol +"),
                    ],
                    [dict(id="audio:movie", label="Movie Mode")],
                ],
            )
        )
        if self.detail == 'music':
            room_controls = panel.data['rows'][1] + panel.data['rows'][2]
            panel.title = 'Room audio'
            panel.data.update(rows=[room_controls], compact=True)

    def player_panel(self, panel: Panel, source: str) -> None:
        """Author independent player cards; never read the other card's snapshot."""
        snapshot = content.get(source)
        music = snapshot['data']
        connected = music.get('connected', False)
        paused = music.get('paused', True)
        available = connected or (source == 'spotify' and music.get('available', False))
        label = 'Spotify' if source == 'spotify' else 'MPD'
        panel.title = label + ' · Now playing'
        panel.image_url = music.get('image_url', '')
        panel.set_content(WidgetContent(
            source=source, source_label=label,
            title=music.get('title') or 'Choose something to play',
            artist=music.get('artist') or ('Browse your Spotify music' if source == 'spotify' else 'Browse your music library'),
            album=music.get('album', ''),
            playing=bool(connected and not paused),
            status=snapshot['state'],
            state_label=('PLAYING' if not paused else 'PAUSED') if connected else 'NOT ACTIVE',
            position_seconds=music.get('position', 0),
            duration_seconds=music.get('duration', 0),
            sampled_at=snapshot.get('updated', ''),
            position=duration(music.get('position')) + ' / ' + duration(music.get('duration')),
            progress=min(1, music.get('position', 0) / max(1, music.get('duration', 0))),
            controls=[
                dict(id=f'music:control:{source}:previous', label='Previous', glyph='≪', enabled=bool(connected and music.get('can_previous'))),
                dict(id=f'music:control:{source}:pause', label='Pause' if not paused else 'Play', glyph='Ⅱ' if not paused else '▶', enabled=bool(available and (source == 'spotify' or music.get('can_pause')))),
                dict(id=f'music:control:{source}:skip', label='Next', glyph='≫', enabled=bool(connected and music.get('can_next'))),
                dict(id=f'music:browse:{source}', label='Browse', enabled=True),
            ],
        ))

    def music_queue(self, panel: Panel) -> None:
        panel.height = 440
        music = content.get('mpd')["data"] if self.detail == 'music' else self.music['data']
        rows = music.get("queue", [])
        panel.type = "music_queue"
        panel.title = "MPD play queue" if self.detail == 'music' else 'Play queue'
        panel.set_content(
            WidgetContent(
                total=music.get("queue_total", len(rows)),
                start=music.get("queue_start", 0),
                current_id=music.get("current_id", ""),
                note="" if rows else "Queue unavailable for this source",
                items=[
                    dict(
                        id=t.get("id", ""),
                        title=t["title"],
                        subtitle=t.get("artist", ""),
                        time=duration(float(t.get("duration") or 0)),
                        position=t.get("position", i),
                        current=t.get("current", False),
                        action_id=(
                            "queue:play:" + t["id"] if t.get("id", "").isdigit() else ""
                        ),
                    )
                    for i, t in enumerate(rows)
                ],
            )
        )


def apply_live(document: Screen, detail: str | None = None) -> Screen:
    """Leave preview screens intact when no content configuration exists."""
    config = configuration()
    if config is None:
        return document
    return LiveWidgets(config, detail).apply(document)


def item_screen(document: Screen, kind: str, key: str) -> Screen:
    """Expand a selected provider item without losing published details."""
    source = {"news": "news", "event": "calendars", "email": "emails"}[kind]
    rows = content.get(source)["data"].get("items", [])
    row = next((row for row in rows if row.get("key") == key), None)
    if row is None:
        raise ValueError("Item no longer available")

    document.id = kind + ":" + key
    document.detail = True
    document.layout = "grid"
    if kind == "email":
        fields = [
            Fact(label=label, value=row.get(field, ""))
            for field, label in [
                ("subject", "Subject"),
                ("sender", "From"),
                ("date", "Date"),
                ("brief_summary", "Summary"),
                ("detailed_summary", "Details"),
                ("message_id", "Message ID"),
                ("thread_id", "Thread ID"),
            ]
        ]
        fields.extend(
            Fact(
                label=name,
                value=(
                    value
                    if isinstance(value, str)
                    else json.dumps(value, ensure_ascii=False)
                ),
            )
            for name, value in row.get("extra", {}).items()
        )
        document.title = "Important email"
        document.panels = [
            Panel(
                id="selected.email." + key,
                title=row.get("subject", "Email"),
                body="",
                type="email_detail",
                action_id="back",
                span=6,
                height=410,
                data=EmailDetailContent(fields=fields),
            )
        ]
        return document

    body = (
        row.get("summary", "")
        + "\n\n"
        + row.get("source", "")
        + "\n"
        + row.get("url", "")
        if kind == "news"
        else row["day"]
        + " · "
        + row["time"]
        + " · "
        + row["calendar"]
        + "\n"
        + row.get("location", "")
        + "\n\n"
        + row.get("description", "")
    )
    document.title = "News briefing" if kind == "news" else "Calendar event"
    document.panels = [
        Panel(
            id="selected.article",
            title=row["title"],
            body=body,
            type="article",
            action_id="back",
            span=6,
            height=360,
            data=WidgetContent(),
            image_url=row.get("image_url", ""),
        )
    ]
    return document
