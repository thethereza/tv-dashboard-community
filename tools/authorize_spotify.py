"""One-time Spotify PKCE authorization; credentials stay in ignored runtime storage.

Run `start --client-id ID`, approve the printed URL, then run `complete` and
paste the complete callback URL into the hidden prompt. No callback web server
is needed: the browser's loopback connection error is expected in this flow.
"""

import argparse
import base64
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


RUNTIME = Path(__file__).resolve().parents[1] / ".runtime"
REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = " ".join([
    "user-read-playback-state", "user-modify-playback-state",
    "user-read-currently-playing", "user-library-read",
    "playlist-read-private", "playlist-read-collaborative",
])


def save_private(path, value):
    """Atomically replace a credential file without ever creating it readable by others."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".spotify-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def start(client_id):
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    pending = dict(client_id=client_id, verifier=verifier,
                   state=secrets.token_urlsafe(32), created=time.time())
    save_private(RUNTIME / "spotify-pending.json", pending)
    return "https://accounts.spotify.com/authorize?" + urlencode(dict(
        client_id=client_id, response_type="code", redirect_uri=REDIRECT,
        scope=SCOPES, state=pending["state"],
        code_challenge_method="S256", code_challenge=challenge,
    ))


def callback_code(callback, pending):
    """Accept only the registered callback and this unexpired authorization attempt."""
    parsed = urlsplit(callback)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "http", "127.0.0.1:8888", "/callback"
    ) or parsed.fragment:
        raise ValueError("Paste the complete registered callback URL.")
    if not 0 <= time.time() - pending["created"] <= 1800:
        raise ValueError("Authorization expired. Run start again.")
    query = parse_qs(parsed.query)
    state = query.get("state", [])
    if len(state) != 1 or not secrets.compare_digest(state[0], pending["state"]):
        raise ValueError("Authorization state does not match. Run start again.")
    if "error" in query:
        raise ValueError("Spotify authorization was declined. Run start again.")
    code = query.get("code", [])
    if len(code) != 1 or not code[0]:
        raise ValueError("Callback is missing its authorization code.")
    return code[0]


def complete(callback):
    path = RUNTIME / "spotify-pending.json"
    pending = json.loads(path.read_text())
    code = callback_code(callback, pending)
    body = urlencode(dict(
        client_id=pending["client_id"], grant_type="authorization_code",
        code=code, redirect_uri=REDIRECT, code_verifier=pending["verifier"],
    )).encode()
    request = Request("https://accounts.spotify.com/api/token", data=body,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urlopen(request, timeout=20) as response:
        tokens = json.load(response)
    if not tokens.get("access_token") or not tokens.get("refresh_token"):
        raise ValueError("Spotify did not return the required credentials.")
    tokens.update(client_id=pending["client_id"],
                  expires_at=time.time() + tokens["expires_in"])
    save_private(RUNTIME / "spotify-tokens.json", tokens)
    path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start").add_argument("--client-id", required=True)
    commands.add_parser("complete")
    args = parser.parse_args()
    try:
        if args.command == "start":
            print(start(args.client_id))
        else:
            complete(getpass.getpass("Complete callback URL (hidden): ").strip())
            print("Spotify authorization saved privately. Native browsing is not yet connected.")
    except HTTPError as error:
        raise SystemExit(f"Spotify token exchange failed (HTTP {error.code}); run start again.")
    except (ValueError, OSError, URLError, KeyError):
        raise SystemExit("Authorization failed or expired; check the callback and run start again.")


if __name__ == "__main__":
    main()
