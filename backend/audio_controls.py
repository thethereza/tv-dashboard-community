"""Optional Home Assistant actions and local audio output volume."""

import json
import os
import re
import subprocess

try:
    from .environment import read, request
except ImportError:
    from environment import read, request
try:
    from .integrations import enabled, require
except ImportError:
    from integrations import enabled, require


def pactl(config, action, percent=None):
    settings = require(config, "audio_output")
    env = os.environ.copy()
    if settings.get("runtime_dir"):
        env["XDG_RUNTIME_DIR"] = settings["runtime_dir"]
    args = ["pactl", action, settings.get("sink", "@DEFAULT_SINK@")]
    if percent is not None:
        args.append(percent)
    return subprocess.run(args, env=env, check=True, capture_output=True, text=True, timeout=3)


def sink_volume(config):
    match = re.search(r"(\d+)%", pactl(config, "get-sink-volume").stdout)
    if match is None:
        raise RuntimeError("Shared output volume unavailable")
    return int(match[1])


def status(config):
    value = {"amplifier": "unavailable", "volume_status": "unavailable"}
    if enabled(config, "home_assistant") and config["home_assistant"].get("amplifier_entity"):
        try:
            value["amplifier"] = read(config, "states/" + config["home_assistant"]["amplifier_entity"]).get("state", "unknown")
        except (OSError, ValueError):
            pass
    try:
        value.update(volume_percent=sink_volume(config), volume_status="ready")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        pass
    return value


def control(action, config):
    settings = require(config, "home_assistant")
    routes = {
        "audio:amp-on": ("switch/turn_on", "amplifier_entity"),
        "audio:amp-off": ("switch/turn_off", "amplifier_entity"),
        "audio:movie": ("scene/turn_on", "movie_scene"),
    }
    if action not in routes:
        raise ValueError("Unknown audio device action")
    route, key = routes[action]
    if not settings.get(key):
        raise ValueError("Audio device not configured")
    request(config, "services/" + route, json.dumps({"entity_id": settings[key]}).encode())
