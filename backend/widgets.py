"""Small objects for authoring native widget content without nested dictionaries.

Only explicitly supplied fields are serialized. That matters for the TV's
widget defaults: an omitted option must stay omitted rather than becoming null
or gaining a Python-side default. Extra provider fields are retained so a list
item can carry a URL, calendar metadata, or future renderer options unchanged.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class WidgetContent(BaseModel):
    """Extensible content for a widget, including renderer-specific options."""

    model_config = ConfigDict(extra="allow")

    @classmethod
    def from_row(cls, row: dict, **changes) -> Self:
        """Keep provider metadata while adding presentation/action fields."""
        return cls(**(row | changes))

    def to_data(self) -> dict[str, JsonValue]:
        return self.model_dump(mode="json", exclude_unset=True)


class ListItem(WidgetContent):
    """A headline, event, email summary, or other selectable row."""

    title: str
    subtitle: str = ""
    action_id: str = ""
    key: str = ""
    image_url: str = ""
    glyph: str = ""


class Fact(WidgetContent):
    """A labeled value, also used for the fields of an expanded email."""

    label: str
    value: JsonValue


class ForecastHour(WidgetContent):
    label: str
    value: str
    icon: str
    precipitation: str = ""


class ForecastDay(WidgetContent):
    label: str
    high: str
    low: str
    icon: str


class QueueTrack(WidgetContent):
    title: str
    artist: str = ""
    duration: str = ""


class AppIcon(WidgetContent):
    """Resolve an official app icon from the installed Android package."""

    action_id: str
    package_name: str


class SourceChoice(WidgetContent):
    id: str
    label: str
    selected: bool


class ChartPoint(WidgetContent):
    label: str
    value: float | int


class ListContent(WidgetContent):
    items: list[ListItem] = Field(default_factory=list)
    empty: str = ""
    count: str = ""
    status: str = ""


class WeatherContent(WidgetContent):
    condition: str = ""
    unit: str = ""
    forecast: list[ForecastHour] = Field(default_factory=list)
    weekly: list[ForecastDay] = Field(default_factory=list)


class NewsContent(WidgetContent):
    briefings: list[ListItem] = Field(default_factory=list)
    count: str = ""
    auto_scroll: bool = True
    scroll_seconds: int = 8
    status: str = ""


class MusicContent(WidgetContent):
    title: str
    artist: str
    source: str
    progress: float | int
    position: str
    queue: list[QueueTrack] = Field(default_factory=list)


class FactsContent(WidgetContent):
    items: list[Fact]


class EmailDetailContent(WidgetContent):
    fields: list[Fact]


class ChartContent(WidgetContent):
    summary: str
    points: list[ChartPoint]
