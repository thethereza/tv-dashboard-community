"""Version-one wire models and the Python API used to build dashboard screens.

FastAPI serializes Screen objects to the same JSON protocol consumed by the TV.
Panel content accepts either typed widget objects or existing plain JSON data.
"""

from typing import Literal
from pydantic import BaseModel, Field, JsonValue, field_validator, model_validator

try:
    from .widgets import WidgetContent
except ImportError:
    from widgets import WidgetContent


class Theme(BaseModel):
    """Shared visual tokens, loaded from theme.json on each screen request."""

    background: str = "#081323"
    panel: str = "#18304C"
    accent: str = "#75CFFF"
    text: str = "#EDF7FF"
    muted: str = "#8299AD"
    warm: str = "#F1CB91"
    panelOpacity: float = Field(default=0.88, ge=0, le=1)
    cornerRadius: int = Field(default=20, ge=0, le=48)
    panelPadding: int = Field(default=18, ge=8, le=40)
    titleSize: int = Field(default=22, ge=16, le=40)
    bodySize: int = Field(default=17, ge=14, le=32)


class PanelAction(BaseModel):
    """A button whose identifier is passed back to the Python action handler."""

    id: str
    label: str
    glyph: str = ""
    tint: str = ""


class Panel(BaseModel):
    """One native widget: content, layout, and remote-control actions."""

    id: str
    title: str
    body: str = ""
    type: str = "text"
    action_id: str
    span: int = Field(default=1, ge=1, le=6)
    actions: list[PanelAction] = Field(default_factory=list)
    show_actions: bool = False
    html: str = ""
    image_url: str = ""
    stream_url: str = ""
    temperature: str = ""
    data: dict[str, JsonValue] = Field(default_factory=dict)
    visible: bool = True
    height: int = Field(default=166, ge=64, le=500)
    region: Literal["main", "rail", "dock"] = "main"

    @field_validator("data", mode="before")
    @classmethod
    def serialize_content(cls, value):
        # Keep data's public JSON schema unchanged while accepting helper objects.
        return value.to_data() if isinstance(value, WidgetContent) else value

    def set_content(self, value: WidgetContent | dict[str, JsonValue]) -> "Panel":
        """Replace this widget's content, retaining its layout and actions."""
        self.data = self.serialize_content(value)
        return self

    def update_content(self, value: WidgetContent) -> "Panel":
        """Overlay content without losing compact/expanded presentation options."""
        # Assignment marks data as authored even when the panel started empty,
        # so WebSocket serialization includes this update as well as HTTP.
        self.data = self.data | value.to_data()
        return self


class Screen(BaseModel):
    """A complete renderable document; return it directly from an API handler."""

    version: Literal[1] = 1
    revision: int = Field(default=1, ge=1)
    id: str
    title: str
    subtitle: str = ""
    clock: str = ""
    badge: str = ""
    columns: int = Field(default=3, ge=1, le=6)
    layout: Literal["grid", "columns"] = "grid"
    main_weight: float = Field(default=2.0, ge=0.5, le=4)
    background: Literal["solid", "transparent", "gradient"] = "solid"
    theme: Theme
    panels: list[Panel] = Field(max_length=100)
    detail: bool = False
    dismiss: bool = False
    open_url: str = ""

    @model_validator(mode="after")
    def valid_grid(self):
        ids = [panel.id for panel in self.panels]
        if len(ids) != len(set(ids)):
            raise ValueError("Panel IDs must be unique")
        if any(panel.span > self.columns for panel in self.panels):
            raise ValueError("Panel span exceeds grid columns")
        return self

    def panel(self, panel_id: str) -> Panel:
        """Find an authored widget by its stable identifier."""
        return next(panel for panel in self.panels if panel.id == panel_id)

    def to_event_data(self) -> dict:
        """Preserve the original push protocol's omitted/default field behavior.

        HTTP routes apply all protocol defaults through response_model=Screen.
        Generated WebSocket screens historically include only authored fields.
        """
        return self.model_dump(exclude_unset=True)


class Action(BaseModel):
    """A remote selection, with a client-generated id for retry deduplication."""

    action_id: str = Field(min_length=1, max_length=256)
    request_id: str = Field(min_length=1, max_length=128)
    revision: int = 1
    screen_id: str = "home"
    value: JsonValue = None


class ConnectedClients(BaseModel):
    connected: int


class DashboardEvent(BaseModel):
    """An overlay activation, content update, or provider-refresh notification."""

    type: Literal["activate", "update", "refresh"]
    screen: Screen | None = None

    def to_message(self) -> dict:
        message = {"type": self.type}
        if self.screen is not None:
            message["screen"] = self.screen.to_event_data()
        return message
