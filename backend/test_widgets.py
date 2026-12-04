"""Exercise the new authoring API at the JSON boundary used by the native app."""

import json

from examples import build_example_screen
from protocol import DashboardEvent, Panel, Screen
from widgets import ListContent, ListItem, WeatherContent


def test_object_authored_screen_round_trips_through_wire_protocol():
    screen = build_example_screen()
    assert isinstance(screen, Screen)
    wire = json.loads(screen.model_dump_json())
    restored = Screen.model_validate(wire)
    assert (
        restored.panel("weather").data["forecast"][0]["precipitation"] == "20% · 0.01in"
    )
    assert restored.panel("news").data["items"][0]["action_id"] == "news"
    # Optional row fields must not appear merely because the helper defines them.
    assert "image_url" not in restored.panel("news").data["items"][0]


def test_list_item_keeps_provider_extensions_without_mutating_source():
    source = {
        "key": "story",
        "title": "A headline",
        "source": "Publisher",
        "url": "https://example.org/story",
    }
    row = ListItem.from_row(source, subtitle="Publisher", action_id="news:story")
    panel = Panel(
        id="news", title="News", action_id="news", data=ListContent(items=[row])
    )
    assert panel.data["items"][0] == dict(
        source, subtitle="Publisher", action_id="news:story"
    )
    assert "action_id" not in source


def test_updating_live_content_preserves_template_options_and_other_panels():
    original = WeatherContent(condition="Clear", compact=True)
    first = Panel(id="first", title="Weather", action_id="weather", data=original)
    second = Panel(id="second", title="Weather", action_id="weather", data=original)
    first.update_content(WeatherContent(condition="Cloudy"))
    assert first.data == {"condition": "Cloudy", "compact": True}
    assert second.data == {"condition": "Clear", "compact": True}


def test_content_added_after_construction_is_included_in_push_messages():
    screen = Screen(
        id="home",
        title="Dashboard",
        theme=build_example_screen().theme,
        panels=[Panel(id="news", title="News", action_id="news")],
    )
    screen.panel("news").update_content(
        ListContent(items=[ListItem(title="New story")])
    )
    message = DashboardEvent(type="update", screen=screen).to_message()
    assert message["screen"]["panels"][0]["data"]["items"] == [{"title": "New story"}]
