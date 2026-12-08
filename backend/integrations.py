"""Explicit opt-in for optional providers and local integrations."""

PROVIDER_MODULE = {
    "audio": "home_assistant", "environment": "home_assistant",
    "sensor_readings": "home_assistant", "sensor_history": "home_assistant",
    "weather_history": "home_assistant", "weather_rain_history": "home_assistant",
    "weather_observations": "noaa_observations", "weather_gusts": "weather",
    "emails": "important_email",
}


def enabled(config, module):
    section = (config or {}).get(module)
    return isinstance(section, dict) and section.get("enabled") is True


def require(config, module):
    if not enabled(config, module):
        raise OSError(f"{module} integration is disabled")
    return config[module]
