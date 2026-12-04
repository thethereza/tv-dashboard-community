"""Native screen templates, separated from HTTP routes and provider I/O.

Every builder returns protocol objects. Live content replaces the sample widget
content later; layout and remote actions retain their existing identifiers.
"""

from datetime import datetime, timedelta
import os
from zoneinfo import ZoneInfo

try:
    from .protocol import Panel, PanelAction, Screen, Theme
    from .launcher import APP_SHORTCUTS
    from .widgets import (
        WidgetContent,
        ListItem,
        Fact,
        ForecastHour,
        ForecastDay,
        QueueTrack,
        WeatherContent,
        NewsContent,
        MusicContent,
        ListContent,
        FactsContent,
        ChartContent,
        ChartPoint,
    )
except ImportError:
    from protocol import Panel, PanelAction, Screen, Theme
    from launcher import APP_SHORTCUTS
    from widgets import (
        WidgetContent,
        ListItem,
        Fact,
        ForecastHour,
        ForecastDay,
        QueueTrack,
        WeatherContent,
        NewsContent,
        MusicContent,
        ListContent,
        FactsContent,
        ChartContent,
        ChartPoint,
    )


def sample_panels(detail: str | None, music_state: dict) -> list[Panel]:
    """Build the preview content and app actions used before live data is applied."""
    cards = [
        Panel(id=k, title=t, body=b, action_id=k)
        for k, t, b in [
            ("weather", "☀  21° · Clear", "Today 21° / 14°   •   Tomorrow ☁ 19°"),
            (
                "agenda",
                "Your evening",
                "18:30 Dinner with friends\nTomorrow · 09:00 Project review",
            ),
            (
                "email",
                "Needs your attention",
                "Travel confirmation\nAlex · Plans for the weekend",
            ),
            ("camera", "Front door", "Camera preview · configure a stream URL"),
            (
                "music",
                "Now playing",
                ("Paused" if music_state["paused"] else "Playing")
                + " · "
                + ["Midnight City — M83", "Intro — The xx"][music_state["track"] % 2]
                + "\nVolume "
                + str(music_state["volume"])
                + "%",
            ),
            (
                "news",
                "Headlines",
                "A calmer view of your world\nSelect to explore today’s stories",
            ),
            ("html", "At a glance", "Your rendered HTML content"),
            ("apps", "Your apps", "Netflix   •   YouTube   •   Plex   •   Prime Video"),
        ]
    ]
    for card in cards:
        card.type = card.id
        card.span = 1 if detail else 2
        card.set_content(WidgetContent())
        if card.id == "weather":
            card.temperature = "21°"
            card.set_content(
                WeatherContent(
                    eyebrow="WEATHER",
                    condition="Partly cloudy",
                    unit="C",
                    forecast=[
                        ForecastHour(label=k, value=v, icon=g)
                        for k, v, g in [
                            ("NOW", "21°", "sun"),
                            ("19:00", "19°", "cloud"),
                            ("20:00", "18°", "cloud"),
                            ("21:00", "17°", "moon"),
                            ("22:00", "16°", "moon"),
                        ]
                    ],
                )
            )
        if card.id == "agenda":
            card.title = "Coming up"
            card.set_content(
                ListContent(
                    count="2 EVENTS",
                    items=[
                        ListItem(
                            time="18:30",
                            day="TODAY",
                            title="Dinner with friends",
                            subtitle="Personal · This evening",
                        ),
                        ListItem(
                            time="09:00",
                            day="TOMORROW",
                            title="Project review",
                            subtitle="Your first appointment",
                        ),
                    ],
                )
            )
        if card.id == "email":
            card.title = "Needs attention"
            card.set_content(
                ListContent(
                    count="02",
                    items=[
                        ListItem(
                            glyph="T",
                            title="Your trip is coming up",
                            subtitle="Travel · Confirmation to review",
                        ),
                        ListItem(
                            glyph="A",
                            title="Plans for the weekend",
                            subtitle="Alex · Waiting for your reply",
                        ),
                    ],
                )
            )
        if card.id == "news":
            card.set_content(
                NewsContent(
                    eyebrow="THE BRIEFING",
                    headline="A new chapter\nfor the night sky",
                    source="Demo feed · Science & discovery",
                    count="05 STORIES",
                )
            )
        if card.id == "camera":
            card.stream_url = os.environ.get("DASHBOARD_CAMERA_URL", "")
            card.set_content(
                WidgetContent(
                    badge="ILLUSTRATION",
                    caption="A window into home",
                    subtitle="Camera preview · connect your feed",
                )
            )
        if card.id == "music":
            card.set_content(
                MusicContent(
                    title=["Midnight City", "Intro"][music_state["track"] % 2],
                    artist=["M83 · Hurry Up, We’re Dreaming", "The xx · xx"][
                        music_state["track"] % 2
                    ],
                    source=("PAUSED" if music_state["paused"] else "LIVING ROOM")
                    + " · "
                    + str(music_state["volume"])
                    + "%",
                    progress=0.54,
                    position="2:14 / 4:03",
                )
            )
            card.actions = [
                PanelAction(id=k, label=v, glyph=g)
                for k, v, g in [
                    ("pause", "Play / Pause", "▶" if music_state["paused"] else "Ⅱ"),
                    ("skip", "Next", "››"),
                    ("volume", "Volume +", "＋"),
                ]
            ]
        if card.id == "html":
            card.visible = bool(detail)
            card.html = '<html><body style="color:#edf7ff;font:24px sans-serif"><h2>Home looks good.</h2><p>A quiet space for the things that matter.</p></body></html>'
        if card.id == "apps":
            card.span = 1 if detail else 6
            card.title = "Your apps"
            card.show_actions = True
            card.actions = [shortcut.action() for shortcut in APP_SHORTCUTS]
            card.update_content(
                WidgetContent(icons=[shortcut.icon() for shortcut in APP_SHORTCUTS])
            )
    return cards


def arrange_panels(cards: list[Panel], detail: str | None, music_state: dict) -> None:
    """Apply the existing overview spans, rail placement, and compact content."""
    today = datetime.now(ZoneInfo("UTC")).date()
    week = [
        ("18:30", "Dinner with friends"),
        ("10:00", "Weekend market"),
        ("11:30", "Brunch"),
        ("09:00", "Project review"),
        ("14:00", "Dentist"),
        ("18:00", "Dinner reservation"),
        ("10:30", "Team check-in"),
    ]
    attention = [
        ("T", "Travel confirmation", "Travel · Review before tomorrow"),
        ("A", "Weekend plans", "Alex · Waiting for a reply"),
        ("I", "Invoice to review", "Accounts · Received today"),
        ("P", "Delivery arriving tomorrow", "Home · Track your package"),
        ("C", "Invitation needs a reply", "Calendar · Monday morning"),
        ("R", "Renewal coming up", "Subscriptions · This week"),
        ("D", "Document ready to sign", "Documents · Action requested"),
        ("H", "Your home summary", "Home · Daily digest"),
        ("N", "A story you saved", "News · Read when you have time"),
    ]
    for card in cards:
        card.region = "main"
        if card.id == "agenda":
            card.title = "Week ahead"
            card.set_content(
                ListContent(
                    week=True,
                    count="NEXT 7 DAYS",
                    row_height=22 if detail else 16,
                    items=[
                        ListItem(
                            day=(today + timedelta(days=i)).strftime("%a %d").upper(),
                            time=time,
                            title=title,
                        )
                        for i, (time, title) in enumerate(week)
                    ],
                )
            )
        if card.id == "email":
            card.set_content(
                ListContent(
                    rail=True,
                    count="09",
                    items=[
                        ListItem(glyph=g, title=t, subtitle=s) for g, t, s in attention
                    ],
                )
            )
        if not detail:
            if card.id == "weather":
                card.span = 6
                card.height = 100
                card.update_content(WidgetContent(compact=True))
                card.update_content(
                    WeatherContent(
                        forecast=[
                            ForecastHour(label=k, value=v, icon=g, precipitation=r)
                            for k, v, g, r in [
                                ("NOW", "21°", "sun", "0% · 0mm"),
                                ("19:00", "19°", "cloud", "10% · 0mm"),
                                ("20:00", "18°", "cloud", "20% · 0.1mm"),
                                ("21:00", "17°", "moon", "10% · 0mm"),
                                ("22:00", "16°", "moon", "0% · 0mm"),
                            ]
                        ]
                    )
                )
                card.update_content(
                    WeatherContent(
                        weekly=[
                            ForecastDay(
                                label=(today + timedelta(days=i))
                                .strftime("%a")
                                .upper(),
                                high=str(21 - i % 3) + "°",
                                low=str(14 - i % 2) + "°",
                                icon=[
                                    "sun",
                                    "cloud",
                                    "sun",
                                    "cloud",
                                    "cloud",
                                    "sun",
                                    "sun",
                                ][i],
                            )
                            for i in range(7)
                        ]
                    )
                )
            elif card.id == "agenda":
                card.span = 3
                card.height = 154
            elif card.id == "email":
                card.region = "rail"
                card.height = 356
            elif card.id == "apps":
                card.region = "dock"
            elif card.id == "news":
                card.span = 3
                card.height = 154
                card.update_content(
                    NewsContent(
                        briefings=[
                            ListItem(title=t, source=u)
                            for t, u in [
                                ("A new chapter for the night sky", "SCIENCE · 3 MIN"),
                                ("The cities finding room for nature", "WORLD · 4 MIN"),
                                (
                                    "Small discoveries, bigger possibilities",
                                    "TECHNOLOGY · 2 MIN",
                                ),
                            ]
                        ]
                    )
                )
            elif card.id in {"camera", "music"}:
                card.span = 2
                card.height = 100
                card.update_content(WidgetContent(compact=True))
                if card.id == "camera":
                    card.update_content(WidgetContent(caption="Front entrance"))
                if card.id == "music":
                    card.span = 4
                    card.update_content(
                        WidgetContent(
                            queue=[
                                QueueTrack(
                                    title=(
                                        "Intro"
                                        if music_state["track"] % 2 == 0
                                        else "Midnight City"
                                    ),
                                    artist=(
                                        "The xx"
                                        if music_state["track"] % 2 == 0
                                        else "M83"
                                    ),
                                    duration=(
                                        "2:07"
                                        if music_state["track"] % 2 == 0
                                        else "4:03"
                                    ),
                                ),
                                QueueTrack(
                                    title=(
                                        "Midnight City"
                                        if music_state["track"] % 2 == 0
                                        else "Intro"
                                    ),
                                    artist=(
                                        "M83"
                                        if music_state["track"] % 2 == 0
                                        else "The xx"
                                    ),
                                    duration=(
                                        "4:03"
                                        if music_state["track"] % 2 == 0
                                        else "2:07"
                                    ),
                                ),
                            ]
                        )
                    )
                    card.update_content(
                        WidgetContent(
                            compact_artist=["M83", "The xx"][music_state["track"] % 2]
                        )
                    )
                    card.update_content(
                        WidgetContent(
                            compact_position="2:14 · "
                            + str(music_state["volume"])
                            + "%"
                        )
                    )
    order = {
        k: i
        for i, k in enumerate(
            ["weather", "agenda", "news", "music", "camera", "email", "html", "apps"]
        )
    }
    cards.sort(key=lambda c: order[c.id])


def expanded_panels(cards: list[Panel], detail: str | None) -> list[Panel]:
    """Keep the selected widget and its existing companion panels in detail views."""
    layout = cards
    if detail:
        selected = next((card for card in cards if card.id == detail))
        selected.span = 6
        selected.height = 300 if detail in {"html", "camera"} else 220
        selected.update_content(WidgetContent(expanded=True))
        layout = [selected]

        def extra(id, type, title, body="", data=None, span=3, height=220):
            return Panel(
                id=id,
                type=type,
                title=title,
                body=body,
                data=data or WidgetContent(),
                action_id=detail,
                span=span,
                height=height,
            )

        if detail == "weather":
            selected.span = 3
            layout.append(
                extra(
                    "weather.conditions",
                    "facts",
                    "Current conditions",
                    data=FactsContent(
                        items=[
                            Fact(label=k, value=v)
                            for k, v in [
                                ("Feels like", "22°"),
                                ("Humidity", "43%"),
                                ("Wind", "8 km/h"),
                                ("Sunset", "16:52"),
                            ]
                        ]
                    ),
                )
            )
            layout.append(
                extra(
                    "weather.forecast",
                    "chart",
                    "Into the evening",
                    data=ChartContent(
                        summary="21° → 16°",
                        points=[
                            ChartPoint(label=k, value=v)
                            for k, v in [
                                ("Now", 21),
                                ("19:00", 19),
                                ("20:00", 18),
                                ("21:00", 17),
                                ("22:00", 16),
                                ("23:00", 16),
                            ]
                        ],
                    ),
                    span=6,
                    height=160,
                )
            )
        elif detail in {"agenda", "email"}:
            selected.span = 6
            selected.height = 220 if detail == "agenda" else 400
        elif detail == "music":
            selected.span = 3
            layout.append(
                extra(
                    "music.queue",
                    "agenda",
                    "Up next",
                    data=ListContent(
                        count="QUEUE",
                        items=[
                            ListItem(
                                time="03:15",
                                day="TRACK 02",
                                title="Intro",
                                subtitle="The xx · xx",
                            ),
                            ListItem(
                                time="04:27",
                                day="TRACK 03",
                                title="Wait",
                                subtitle="M83 · Hurry Up, We’re Dreaming",
                            ),
                        ],
                    ),
                )
            )
        elif detail == "news":
            selected.span = 3
            layout.append(
                extra(
                    "news.article",
                    "article",
                    "From the briefing",
                    "Longer evenings bring a different view of the sky. Familiar constellations return, and a quiet night becomes a chance to look a little closer.\n\nThis is sample editorial content for the dashboard preview. Your selected story will appear here when a news source is connected.",
                )
            )
    return layout


def build_screen(detail: str | None, music_state: dict, theme: Theme) -> Screen:
    """Create a Screen object; data providers are applied separately."""
    cards = sample_panels(detail, music_state)
    arrange_panels(cards, detail, music_state)
    layout = expanded_panels(cards, detail)
    if not detail:
        camera = next((p for p in layout if p.id == "camera"), None)
        if camera:
            camera.id = "music.controls"
            camera.type = "audio_controls"
            camera.title = "Audio controls"
            camera.action_id = "music"
    elif detail == "music":
        layout.append(
            Panel(
                id="music.controls",
                type="audio_controls",
                title="Audio controls",
                action_id="music",
                span=3,
                height=168,
            )
        )

    now = datetime.now(ZoneInfo("UTC"))
    document = Screen(
        layout="grid" if detail else "columns",
        main_weight=2.0,
        subtitle=now.strftime("%A, %B %d") + "  ·  Living room",
        clock=now.strftime("%I:%M").lstrip("0"),
        badge="PREVIEW · SAMPLE DATA",
        version=1,
        columns=6,
        revision=1,
        id=detail or "home",
        title="Good evening." if not detail else detail.title(),
        background=os.environ.get("DASHBOARD_BACKGROUND", "solid"),
        theme=theme,
        panels=layout,
        detail=bool(detail),
    )
    return document
