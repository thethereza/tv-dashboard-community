"""Runnable screen-authoring example; does not change the default dashboard.

Run ``.venv/bin/python -m backend.examples`` to print a protocol document.
Use this style in app.screen() when adding your own backend-authored content.
"""

try:
    from .protocol import Panel, Screen, Theme
    from .widgets import (
        ForecastDay,
        ForecastHour,
        ListContent,
        ListItem,
        WeatherContent,
    )
except ImportError:
    from protocol import Panel, Screen, Theme
    from widgets import ForecastDay, ForecastHour, ListContent, ListItem, WeatherContent


def build_example_screen(theme: Theme | None = None) -> Screen:
    weather = Panel(
        id="weather",
        title="Weather",
        type="weather",
        action_id="weather",
        span=6,
        height=100,
        temperature="64°",
        data=WeatherContent(
            condition="Cloudy",
            unit="F",
            forecast=[
                ForecastHour(
                    label="NOW", value="64°", icon="cloud", precipitation="20% · 0.01in"
                )
            ],
            weekly=[ForecastDay(label="SAT", high="65°", low="55°", icon="rain")],
        ),
    )
    briefings = Panel(
        id="news",
        title="Briefings",
        type="list",
        action_id="news",
        span=6,
        data=ListContent(
            items=[
                ListItem(
                    title="Read today's briefing",
                    subtitle="Select to open the live news feed",
                    action_id="news",
                )
            ],
            empty="No stories available",
        ),
    )
    return Screen(
        id="home",
        title="Dashboard",
        columns=6,
        theme=theme or Theme(),
        panels=[weather, briefings],
    )


if __name__ == "__main__":
    print(build_example_screen().model_dump_json(indent=2))
