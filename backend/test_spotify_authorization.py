"""Security boundaries for the one-time Spotify setup flow."""

import hashlib
import base64
import json
import stat
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from tools import authorize_spotify as auth


def test_pkce_verifier_stays_private_and_matches_challenge(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "RUNTIME", tmp_path)
    query = parse_qs(urlsplit(auth.start("example-client")).query)
    path = tmp_path / "spotify-pending.json"
    pending = json.loads(path.read_text())
    expected = base64.urlsafe_b64encode(
        hashlib.sha256(pending["verifier"].encode()).digest()
    ).decode().rstrip("=")
    assert query["code_challenge"] == [expected]
    assert "code_verifier" not in query
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("url,age", [
    ("http://evil.example/callback?state=valid&code=secret", 0),
    (auth.REDIRECT + "?state=wrong&code=secret", 0),
    (auth.REDIRECT + "?state=valid&code=secret", 1801),
    (auth.REDIRECT + "?state=valid&code=a&code=b", 0),
    (auth.REDIRECT + "?state=valid&error=access_denied", 0),
])
def test_callback_rejects_invalid_redirect_state_or_expiration(url, age):
    with pytest.raises(ValueError):
        auth.callback_code(url, {"state": "valid", "created": time.time() - age})


def test_callback_accepts_matching_attempt():
    assert auth.callback_code(auth.REDIRECT + "?state=valid&code=secret", {
        "state": "valid", "created": time.time(),
    }) == "secret"
