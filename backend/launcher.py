"""App shortcut metadata shared by the screen builder and launch adapter."""

from dataclasses import dataclass

try:
    from .protocol import PanelAction
    from .widgets import AppIcon
except ImportError:
    from protocol import PanelAction
    from widgets import AppIcon


@dataclass(frozen=True)
class AppShortcut:
    id: str
    label: str
    package: str
    glyph: str
    tint: str

    @property
    def action_id(self) -> str:
        return "launch:" + self.id

    def icon(self) -> AppIcon:
        return AppIcon(action_id=self.action_id, package_name=self.package)

    def action(self) -> PanelAction:
        return PanelAction(
            id=self.action_id, label=self.label, glyph=self.glyph, tint=self.tint
        )


APP_SHORTCUTS = (
    AppShortcut(
        id="netflix",
        label="Netflix",
        package="com.netflix.ninja",
        glyph="N",
        tint="#F34D5B",
    ),
    AppShortcut(
        id="youtube",
        label="YouTube",
        package="com.amazon.firetv.youtube",
        glyph="▶",
        tint="#FF7570",
    ),
    AppShortcut(
        id="plex",
        label="Plex",
        package="com.plexapp.android",
        glyph="›",
        tint="#EDC16F",
    ),
    AppShortcut(
        id="prime",
        label="Prime Video",
        package="com.amazon.firebat",
        glyph="a",
        tint="#75C9EE",
    ),
    AppShortcut(
        id="crunchyroll",
        label="Crunchyroll",
        package="com.crunchyroll.crunchyroid",
        glyph="C",
        tint="#F47521",
    ),
    AppShortcut(
        id="appletv",
        label="Apple TV",
        package="com.apple.atve.amazon.appletv",
        glyph="tv",
        tint="#F0F4F7",
    ),
)
