"""US National Weather Service forecast adapter, including source timestamps."""

import json
from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo


@lru_cache(maxsize=16)
def endpoints(latitude, longitude):
    try:
        from .providers import fetch
    except ImportError:
        from providers import fetch
    return json.loads(
        fetch(f"https://api.weather.gov/points/{latitude:.4f},{longitude:.4f}")
    )["properties"]


def symbol(text):
    value = text.lower()
    if "thunder" in value:
        return "storm"
    if any(v in value for v in ["snow", "sleet", "ice"]):
        return "snow"
    if any(v in value for v in ["rain", "shower", "drizzle"]):
        return "rain"
    if any(v in value for v in ["cloud", "fog", "haze"]):
        return "cloud"
    return "moon" if "night" in value else "sun"


def weather(config):
    try:
        from .providers import fetch
    except ImportError:
        from providers import fetch
    c = config["weather"]
    links = endpoints(float(c["latitude"]), float(c["longitude"]))
    hourly = json.loads(fetch(links["forecastHourly"]))["properties"]
    daily = json.loads(fetch(links["forecast"]))["properties"]
    zone = ZoneInfo(config.get("timezone", "UTC"))
    now = datetime.now(zone)
    hours = [h for h in hourly["periods"] if datetime.fromisoformat(h["endTime"]) > now]
    if not hours:
        raise ValueError("NWS returned no current forecast hours")

    def temp(value, unit):
        if value is None:
            return "—"
        target = "F" if c.get("unit") == "fahrenheit" else "C"
        if unit != target:
            value = value * 9 / 5 + 32 if target == "F" else (value - 32) * 5 / 9
        return str(round(value)) + "°"

    def precipitation(h):
        value = (h.get("probabilityOfPrecipitation") or {}).get("value")
        return (str(round(value)) + "%" if value is not None else "—") + " · —"

    first = hours[0]
    week = {}
    for h in daily["periods"]:
        day = datetime.fromisoformat(h["startTime"]).astimezone(zone).date()
        row = week.setdefault(
            day,
            dict(
                label=day.strftime("%a").upper(),
                high="—",
                low="—",
                icon=symbol(h["shortForecast"]),
            ),
        )
        row["high" if h["isDaytime"] else "low"] = temp(
            h["temperature"], h["temperatureUnit"]
        )
        if h["isDaytime"]:
            row["icon"] = symbol(h["shortForecast"])
    humidity = (first.get("relativeHumidity") or {}).get("value")
    return dict(
        temperature=temp(first["temperature"], first["temperatureUnit"]),
        unit="F" if c.get("unit") == "fahrenheit" else "C",
        condition=first["shortForecast"],
        icon=symbol(first["shortForecast"]),
        location=c.get("label", "Local forecast"),
        forecast=[
            dict(
                start_time=h["startTime"],
                label=(
                    "NOW"
                    if i == 0
                    else datetime.fromisoformat(h["startTime"])
                    .astimezone(zone)
                    .strftime("%H:%M")
                ),
                value=temp(h["temperature"], h["temperatureUnit"]),
                icon=symbol(h["shortForecast"]),
                precipitation=precipitation(h),
            )
            for i, h in enumerate(hours[:5])
        ],
        chart_hours=[dict(time=h['startTime'], temperature=float(temp(h['temperature'], h['temperatureUnit']).rstrip('°')), rain=(h.get('probabilityOfPrecipitation') or {}).get('value'), wind=h.get('windSpeed', '')) for h in hours[:26]],
        weekly=list(week.values())[:7],
        conditions=[
            dict(label=k, value=v)
            for k, v in [
                (
                    "Humidity",
                    str(round(humidity)) + "%" if humidity is not None else "—",
                ),
                ("Wind", first.get("windSpeed", "—")),
                ("Source", "NWS forecast"),
                ("Updated", hourly.get("updateTime", "")[:16]),
            ]
        ],
        observed=hourly.get("updateTime", ""),
        source="National Weather Service",
        note="Current hour is a forecast estimate. Hourly rainfall amounts are unavailable in this feed.",
        source_url="https://www.weather.gov/",
    )
