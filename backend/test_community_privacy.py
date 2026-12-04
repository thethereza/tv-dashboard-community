import json
import stat
from pathlib import Path

import pytest

from backend import providers
from tools.publish_email import publish


def test_disabled_config_does_not_call_providers(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Disabled provider attempted a call")

    for name in ("weather", "news", "calendars", "spotify", "emails"):
        monkeypatch.setattr(providers, name, forbidden)
    for name in ("mpd", "spotify", "environment", "emails", "calendars", "news", "weather"):
        cache = providers.Content()
        cache.refresh_one(name, {})
        assert cache.get(name)["data"] == {}


def test_validate_and_atomically_publish_email(tmp_path):
    example = Path("examples/email-output.json").read_bytes()
    target = tmp_path / "private" / "feed.json"
    publish(example, target)
    previous = target.read_bytes()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    rows = json.loads(example)
    rows[0]["brief_summary"] = "Visit https://example.test"
    with pytest.raises(ValueError):
        publish(json.dumps(rows).encode(), target)
    assert target.read_bytes() == previous
