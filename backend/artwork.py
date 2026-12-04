"""Bounded MPD artwork cache. Read embedded pictures first, then album-folder art."""

from collections import OrderedDict
import hashlib
import socket
import threading
import time
from pathlib import Path
try:
    from .integrations import require
except ImportError:
    from integrations import require

MAX_BYTES = 5 * 1024 * 1024
cache = OrderedDict()
lock = threading.Lock()


def read_mpd_picture(config, uri, method):
    if method not in {"readpicture", "albumart"} or any(c in uri for c in "\r\n"):
        raise ValueError("Invalid artwork request")
    quoted = '"' + uri.replace("\\", "\\\\").replace('"', '\\"') + '"'
    c = require(config, "mpd")
    result = bytearray()
    mime = ""
    total = None
    with socket.create_connection(
        (c.get("host", "127.0.0.1"), int(c.get("port", 6600))), timeout=3
    ) as sock:
        sock.settimeout(5)
        f = sock.makefile("rwb")
        if not f.readline().startswith(b"OK MPD"):
            raise ValueError("Invalid MPD greeting")
        while total is None or len(result) < total:
            before = len(result)
            f.write(f"{method} {quoted} {before}\n".encode())
            f.flush()
            while True:
                line = f.readline(8192).decode(errors="replace").strip()
                if line == "OK":
                    break
                if not line or line.startswith("ACK"):
                    raise ValueError("Artwork unavailable")
                k, _, v = line.partition(": ")
                if k == "size":
                    total = int(v)
                    if total < 1 or total > MAX_BYTES:
                        raise ValueError("Artwork size outside limit")
                elif k == "type":
                    mime = v
                elif k == "binary":
                    n = int(v)
                    if n < 1 or n > MAX_BYTES - len(result):
                        raise ValueError("Invalid artwork chunk")
                    body = f.read(n)
                    if len(body) != n or f.read(1) != b"\n":
                        raise ValueError("Truncated artwork")
                    result.extend(body)
            if len(result) == before:
                return None
        if len(result) != total:
            raise ValueError("Invalid artwork size")
    data = bytes(result)
    # Serve only supported raster formats, never arbitrary MPD-returned MIME types.
    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError("Unsupported artwork format")
    return data, mime


def folder_picture(config, uri):
    c = config.get("mpd", {})
    if "://" in uri:
        return None
    if "music_directory" not in c and c.get("host", "127.0.0.1") not in {
        "127.0.0.1",
        "localhost",
    }:
        return None
    root = Path(c.get("music_directory", "/srv/music")).resolve()
    song = (root / uri).resolve()
    if not song.is_relative_to(root):
        return None
    names = {p.name.lower(): p for p in song.parent.iterdir() if p.is_file()}
    for name in [
        "cover.jpg",
        "folder.jpg",
        "front.jpg",
        "cover.png",
        "folder.png",
        ".folder.png",
        "front.png",
        "cover.webp",
    ]:
        path = names.get(name)
        if path is None or not path.resolve().is_relative_to(root):
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        body = path.read_bytes()
        if body.startswith(b"\xff\xd8\xff"):
            return body, "image/jpeg"
        if body.startswith(b"\x89PNG\r\n\x1a\n"):
            return body, "image/png"
        if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
            return body, "image/webp"
    return None


def artwork_url(config, uri):
    if not uri:
        return ""
    c = config.get("mpd", {})
    key = hashlib.sha256(
        (
            str(c.get("host", "127.0.0.1")) + ":" + str(c.get("port", 6600)) + "|" + uri
        ).encode()
    ).hexdigest()
    with lock:
        old = cache.get(key)
        if old and time.monotonic() - old["time"] < 3600:
            cache.move_to_end(key)
            return "/artwork/mpd/" + key if old["value"] else ""
    value = None
    for method in ["readpicture", "albumart"]:
        try:
            value = read_mpd_picture(config, uri, method)
        except (OSError, ValueError):
            continue
        if value:
            break
    if value is None:
        try:
            value = folder_picture(config, uri)
        except OSError:
            pass
    with lock:
        cache[key] = dict(time=time.monotonic(), value=value)
        while len(cache) > 12:
            cache.popitem(last=False)
    return "/artwork/mpd/" + key if value else ""


def cached_artwork(key):
    with lock:
        entry = cache.get(key)
        return entry["value"] if entry else None
