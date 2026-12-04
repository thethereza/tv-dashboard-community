"""MET Norway rainfall amounts alongside explicitly attributed NWS probabilities."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time
from zoneinfo import ZoneInfo

CACHE = Path(__file__).resolve().parents[1] / ".runtime/met-weather-cache.json"


def forecast(config):
    try:
        from .providers import fetch
    except ImportError:
        from providers import fetch
    c = config["weather"]
    coords = [round(float(c["latitude"]), 4), round(float(c["longitude"]), 4)]
    try:
        saved = json.loads(CACHE.read_text())
        if saved["coordinates"] == coords and time.time() - saved["fetched"] < 10800:
            return saved["document"]
    except (OSError, ValueError, KeyError):
        pass
    data = json.loads(fetch(f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={coords[0]}&lon={coords[1]}"))
    CACHE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(dict(coordinates=coords, fetched=time.time(), document=data), f)
    return data


def add_rainfall(weather, config):
    raw = forecast(config)
    zone = ZoneInfo(config.get("timezone", "UTC"))
    now = datetime.now(zone).replace(minute=0, second=0, microsecond=0)
    intervals = {
        datetime.fromisoformat(t["time"].replace("Z", "+00:00")): t["data"]["next_1_hours"]["details"]["precipitation_amount"]
        for t in raw["properties"]["timeseries"]
        if "precipitation_amount"
        in t["data"].get("next_1_hours", {}).get("details", {})
    }
    imperial = config["weather"].get("unit") == "fahrenheit"
    unit = "in" if imperial else "mm"

    def display(mm):
        return (
            ("<0.01in" if 0 < mm / 25.4 < 0.005 else f"{mm/25.4:.2f}in")
            if imperial
            else f"{mm:g}mm"
        )

    for hour in weather["forecast"]:
        at = datetime.fromisoformat(hour["start_time"])
        mm = intervals.get(at)
        chance = hour["precipitation"].split(" · ")[0]
        hour.update(
            precipitation=chance + " · " + (display(mm) if mm is not None else "—"),
            rainfall_mm=mm,
            rainfall_source="MET Norway / ECMWF",
        )
    weather["rain_chart"] = [dict(time=at.isoformat(),value=mm/25.4) for at,mm in sorted(intervals.items())]
    totals = []
    for length in [6, 24]:
        values = [intervals.get(now + timedelta(hours=i)) for i in range(length)]
        if all(v is not None for v in values):
            totals.append(
                dict(label=f"Next {length}h rain", value=display(sum(values)))
            )
    weather.update(
        rain_source="NWS CHANCE · MET AMOUNT",
        rain_totals=totals,
        rain_updated=raw["properties"]["meta"]["updated_at"],
        source="NWS + MET Norway",
        note="Temperature, conditions and rain chance: US National Weather Service. Rainfall amounts: MET Norway / ECMWF, a separate forecast model. Amounts cover the following hour; forecasts are estimates. MET data: https://www.met.no/ · CC BY 4.0.",
    )
    return weather
