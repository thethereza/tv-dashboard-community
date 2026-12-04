"""Local music-server adapters; selecting a source never changes playback."""

import socket
try:
    from .integrations import require
except ImportError:
    from integrations import require
from urllib.parse import unquote
try:
    from . import playback
except ImportError:
    import playback


def mpd_command(config, command):
    c = require(config, "mpd")
    with socket.create_connection(
        (c.get("host", "127.0.0.1"), int(c.get("port", 6600))), timeout=3
    ) as sock:
        sock.settimeout(3)
        f = sock.makefile("rwb")
        if not f.readline().startswith(b"OK MPD"):
            raise RuntimeError("Invalid MPD greeting")
        f.write((command + "\n").encode())
        f.flush()
        rows = []
        for _ in range(20000):
            line = f.readline(65536).decode("utf-8", errors="replace").rstrip("\n")
            if line == "OK":
                return rows
            if line.startswith("ACK") or not line:
                raise RuntimeError("MPD command failed")
            k, _, v = line.partition(": ")
            rows.append((k.lower(), v))
        raise RuntimeError("MPD reply too long")


def split_tracks(rows, marker="file"):
    tracks = []
    current = {}
    for key, value in rows:
        if key == marker and current:
            tracks.append(current)
            current = {}
        current[key] = value
    if current:
        tracks.append(current)
    return tracks


def mpd(config):
    state = dict(mpd_command(config, "status"))
    song = dict(mpd_command(config, "currentsong"))
    try:
        from .artwork import artwork_url
    except ImportError:
        from artwork import artwork_url
    image_url = artwork_url(config, song.get("file", ""))
    current = int(state.get("song", -1))
    count = int(state.get("playlistlength", 0))
    # Include past entries so a selection can jump backwards as well as ahead.
    start = max(0, current - 250) if count > 500 else 0
    queue = (
        split_tracks(
            mpd_command(config, f"playlistinfo {start}:{min(count,start+500)}")
        )
        if count
        else []
    )
    return dict(
        connected=True,
        queue_total=count,
        queue_start=start,
        current_id=state.get("songid", ""),
        image_url=image_url,
        title=song.get(
            "title", song.get("file", "No track selected").rsplit("/", 1)[-1]
        ),
        artist=song.get("artist", "MPD music library"),
        album=song.get('album', ''),
        paused=state.get("state") != "play",
        duration=float(
            state.get("duration", song.get("duration", song.get("time", 0)))
        ),
        position=float(state.get("elapsed", 0)),
        can_pause=count > 0,
        can_next=current + 1 < count,
        can_previous=current > 0,
        queue=[
            dict(
                id=t.get("id", ""),
                position=int(t.get("pos", "0")),
                current=t.get("id", "") == state.get("songid", "-1"),
                title=t.get("title", t.get("file", "").rsplit("/", 1)[-1]),
                artist=t.get("artist", ""),
                duration=t.get("duration", t.get("time", "0")),
            )
            for t in queue
        ],
    )


def lms_command(config, command):
    c = require(config, "music_assistant")
    player = c["player_id"]
    with socket.create_connection(
        (c["host"], int(c.get("port", 9090))), timeout=3
    ) as sock:
        sock.settimeout(3)
        sock.sendall((player + " " + command + "\n").encode())
        line = sock.makefile("rb").readline(262144).decode(errors="replace")
    if not line.strip():
        raise RuntimeError("Music Assistant did not respond")
    return [unquote(t).partition(":")[::2] for t in line.split() if ":" in unquote(t)]


def music_assistant(config):
    fields = lms_command(config, "status 0 20 tags:adltu")
    state = {}
    tracks = []
    track = None
    for key, value in fields:
        if key == "playlist index":
            if track:
                tracks.append(track)
            track = {key: value}
        elif track is not None:
            track[key] = value
        else:
            state[key] = value
    if track:
        tracks.append(track)
    index = int(state.get("playlist_cur_index", 0))
    song = next((t for t in tracks if int(t.get("playlist index", -1)) == index), {})
    return dict(
        connected=True,
        image_url=image_url,
        title=song.get("title", "No track selected"),
        artist=song.get("artist", "Music Assistant"),
        paused=state.get("mode") != "play",
        position=float(state.get("time", 0)),
        duration=float(state.get("duration", song.get("duration", 0))),
        can_pause=bool(song),
        can_next=bool(song),
        can_previous=bool(song),
        queue=[
            dict(
                title=t.get("title", ""),
                artist=t.get("artist", ""),
                duration=t.get("duration", 0),
            )
            for t in tracks
            if int(t.get("playlist index", -1)) > index
        ][:3],
    )


def control(config, source, command):
    if source == "mpd":
        with playback.lock:
            return control_mpd(config, command)
    return control_lms(config, command)


def control_mpd(config, command):
    state = dict(mpd_command(config, "status"))
    if command == "pause":
        request = (
            "pause 0"
            if state.get("state") == "pause"
            else "pause 1" if state.get("state") == "play" else "play"
        )
    else:
        request = {"skip": "next", "previous": "previous"}.get(command)
    if not request:
        raise ValueError("Unsupported MPD action")
    starts = request != 'pause 1'
    with playback.starting(config, 'mpd', enabled=starts):
        mpd_command(config, request)
    return mpd(config)

def control_lms(config, command):
    request = {
        "pause": "pause",
        "skip": "playlist index +1",
        "previous": "playlist index -1",
    }.get(command)
    if not request:
        raise ValueError("Unsupported Music Assistant action")
    lms_command(config, request)
    return music_assistant(config)


def play_queue_entry(config, song_id):
    """Jump by MPD's stable queue ID; never clear, reorder or re-add tracks."""
    if not isinstance(song_id, str) or not song_id.isdigit() or len(song_id) > 12:
        raise ValueError("Invalid queue entry")
    try:
        from .music_library import MPD
    except ImportError:
        from music_library import MPD
    with playback.starting(config, 'mpd'):
        with MPD(config) as mpd:
            mpd.command("playid " + song_id)
