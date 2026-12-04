"""Configuration and file resolution for the dashboard's local video playlist."""

from datetime import datetime, timedelta, timezone as utc_timezone
from hashlib import sha256
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError
try:
    from .integrations import enabled
except ImportError:
    from integrations import enabled


Widget = Literal['weather', 'agenda', 'apps', 'news']


class ScreensaverConfig(BaseModel):
    directory: Path
    playlist: list[str] = Field(min_length=1)
    fallback: str | None = None
    widgets: list[Widget] = Field(default_factory=lambda: ['weather', 'apps', 'agenda', 'news'])
    idle_seconds: int = Field(default=120, ge=5)
    width_fraction: float = Field(default=0.20, ge=0.1, le=0.45)
    panel_opacity: float = Field(default=0.52, ge=0, le=1)

    @classmethod
    def from_content(cls, config):
        if not enabled(config, 'screensaver'):
            return None
        try:
            settings = cls.model_validate((config or {}).get('screensaver'))
        except ValidationError:
            return None
        return settings if settings.directory.is_absolute() else None

    def files(self):
        """Resolve only configured MP4 files contained by the configured directory."""
        try:
            directory = self.directory.resolve(strict=True)
        except (OSError, RuntimeError):
            return {}, [], None

        files = {}

        def add(name):
            if not name or Path(name).name != name or Path(name).suffix.lower() != '.mp4':
                return None
            try:
                path = (directory / name).resolve(strict=True)
                if not path.is_relative_to(directory) or not path.is_file():
                    return None
            except (OSError, RuntimeError, ValueError):
                return None
            key = sha256(name.encode()).hexdigest()[:24]
            files[key] = path
            return key

        playlist = list(dict.fromkeys(key for name in self.playlist if (key := add(name))))
        fallback = add(self.fallback)
        return files, playlist, fallback


def next_rain_hour(weather, timezone, now=None):
    """Return the next measurable hourly forecast, using cached point data."""
    zone = ZoneInfo(timezone)
    now = (now or datetime.now(zone)).astimezone(zone)
    hour = now.replace(minute=0, second=0, microsecond=0)
    for point in weather.get('rain_chart', []):
        at = datetime.fromisoformat(point['time']).astimezone(zone)
        if hour <= at < now + timedelta(hours=24) and point['value'] * 25.4 >= 0.1:
            if at <= now:
                return 'Rain forecast this hour'
            time = at.strftime('%I %p').lstrip('0').lower()
            return f'Rain around {time}' + (' tomorrow' if at.date() > now.date() else '')
    return ''


def forecast_window(weather, zone, now):
    """Align six successive clock hours with available forecast data."""
    forecasts = {}
    for point in weather.get('screensaver_hours', weather.get('chart_hours', [])):
        at = datetime.fromisoformat(point['time'])
        if at.tzinfo is None:
            at = at.replace(tzinfo=zone)
        forecasts[at.astimezone(utc_timezone.utc)] = point

    first = now.astimezone(zone).replace(minute=0, second=0, microsecond=0)
    first = first.astimezone(utc_timezone.utc)
    points = []
    for offset in range(6):
        at = first + timedelta(hours=offset)
        local = at.astimezone(zone)
        row = forecasts.get(at, {})
        points.append({
            'label': local.strftime('%I%p').lstrip('0').lower(),
            'temperature': row.get('temperature'),
            'precipitation': row.get('rain'),
        })
    return points


def screensaver_weather(panel, weather, timezone):
    zone = ZoneInfo(timezone)
    now = datetime.now(zone)
    today = now.strftime('%a').upper()
    data = panel.data
    data['today'] = next((day for day in data.get('weekly', []) if day.get('label') == today), None)
    data['forecast_6h'] = forecast_window(weather['data'], zone, now)
    if weather['state'] == 'ready':
        data['next_rain'] = next_rain_hour(weather['data'], timezone, now)
