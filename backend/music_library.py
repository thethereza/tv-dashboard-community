"""Local, rebuildable music catalog. Never writes music or the enrichment database.

MPD owns playable URIs. Enrichment results retain their provenance separately from
current file tags. Catalog replacement is transactional so a failed scan cannot
empty the library seen by readers.
"""

from collections import OrderedDict
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import random
import socket
import shlex
import sqlite3
import threading
try:
    from .integrations import enabled
except ImportError:
    from integrations import enabled
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[1]


def folded(value):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", str(value))
        if not unicodedata.combining(c)
    ).casefold()


def identifier(kind, value):
    return hashlib.sha256((kind + ":" + value).encode()).hexdigest()[:24]


def quoted(value):
    if not isinstance(value, str) or any(c in value for c in "\r\n\0"):
        raise ValueError("Invalid MPD value")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def safe_uri(uri):
    p = PurePosixPath(uri)
    return (
        bool(uri)
        and not p.is_absolute()
        and not any(
            x in {".to_delete", ".."} or x.startswith(".music-cleanup") for x in p.parts
        )
        and "://" not in uri
        and not any(c in uri for c in "\r\n\0")
    )


class MPD:
    """One bounded protocol conversation; also usable against an isolated test MPD."""

    def __init__(self, config):
        c = config.get("mpd", {})
        self.address = (c.get("host", "127.0.0.1"), int(c.get("port", 6600)))

    def __enter__(self):
        self.sock = socket.create_connection(self.address, timeout=5)
        self.sock.settimeout(30)
        self.file = self.sock.makefile("rwb")
        if not self.file.readline().startswith(b"OK MPD"):
            self.__exit__(None, None, None)
            raise OSError("Invalid MPD greeting")
        return self

    def __exit__(self, *args):
        self.file.close()
        self.sock.close()

    def command(self, command):
        self.file.write((command + "\n").encode())
        self.file.flush()
        rows, size = [], 0
        while True:
            line = self.file.readline(65537)
            size += len(line)
            if size > 32 * 1024 * 1024 or len(line) > 65536:
                raise OSError("MPD response exceeds catalog limit")
            if line == b"OK\n":
                return rows
            if not line or line.startswith(b"ACK"):
                raise OSError("MPD operation failed")
            key, _, value = line.decode(errors="replace").rstrip("\n").partition(": ")
            rows.append((key.lower(), value))


def mpd_tracks(rows):
    records, track = [], None
    for key, value in rows:
        if key in {"file", "directory", "playlist"}:
            if track:
                records.append(track)
            track = {"file": [value]} if key == "file" else None
        elif track is not None:
            track.setdefault(key, []).append(value)
    if track:
        records.append(track)
    return records


def first(tags, name, fallback=""):
    values = tags.get(name, [])
    return str(values[0]) if values else fallback


def number(value):
    match = re.match(r"\d+", str(value))
    return int(match[0]) if match else 0


def json_tag(value):
    # Picture bytes live in their source file, not as huge base64 metadata blobs.
    if isinstance(value, bytes):
        return {"binary_bytes": len(value)}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (tuple, list)):
        return [json_tag(v) for v in value]
    return str(value)


def cue_reference(root, uri, cache):
    """Resolve a virtual song to its backing audio and time range safely."""
    match = re.search(r"(?i)\.cue/track(\d+)$", uri)
    if not match:
        return None
    sheet = (root / uri[: match.start() + 4]).resolve()
    if not sheet.is_relative_to(root):
        return None
    if sheet not in cache:
        tracks, current_file, current = [], None, None
        try:
            if sheet.stat().st_size > 2 * 1024 * 1024:
                return None
            for line in sheet.read_text(errors="replace").splitlines():
                if not line.lstrip().upper().startswith(("FILE ", "TRACK ", "INDEX ")):
                    continue
                fields = shlex.split(line)
                if fields[0].upper() == "FILE":
                    candidate = (sheet.parent / fields[1]).resolve()
                    current_file = candidate if candidate.is_relative_to(root) else None
                elif fields[0].upper() == "TRACK":
                    current = {
                        "number": int(fields[1]),
                        "audio_path": str(current_file) if current_file else "",
                    }
                    tracks.append(current)
                elif fields[:2] == ["INDEX", "01"] and current is not None:
                    minute, second, frame = map(int, fields[2].split(":"))
                    current["start"] = minute * 60 + second + frame / 75
            cache[sheet] = tracks
        except (OSError, ValueError, IndexError):
            cache[sheet] = []
    tracks = cache[sheet]
    for i, track in enumerate(tracks):
        if (
            track["number"] == int(match[1])
            and track["audio_path"]
            and "start" in track
        ):
            end = (
                tracks[i + 1].get("start")
                if i + 1 < len(tracks)
                and tracks[i + 1]["audio_path"] == track["audio_path"]
                else None
            )
            return {**track, "end": end, "sheet_path": str(sheet)}
    return None


class Catalog:
    def __init__(self, path=None):
        self.path = Path(path or ROOT / ".runtime/music-library.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.sync_lock = threading.Lock()
        self.play_lock = threading.Lock()
        self.art_locks = [threading.Lock() for _ in range(64)]
        self.art_slots = threading.BoundedSemaphore(4)
        self.error = ""
        self.syncing = False
        self.progress = ""
        self.fingerprint = None
        self.receipts = OrderedDict()
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tracks(
                  id TEXT PRIMARY KEY, uri TEXT UNIQUE NOT NULL, album_id TEXT,
                  artist TEXT,title TEXT,disc INTEGER,track INTEGER,duration REAL,
                  format TEXT,search TEXT,tags TEXT,enrichment TEXT,file_path TEXT,
                  file_signature TEXT,file_tags TEXT,embedded INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS albums(
                  id TEXT PRIMARY KEY,artist_id TEXT,title TEXT,year TEXT,sort TEXT,
                  directory TEXT,representative TEXT,art_file TEXT,search TEXT);
                CREATE TABLE IF NOT EXISTS artists(id TEXT PRIMARY KEY,name TEXT,sort TEXT,letter TEXT);
                CREATE TABLE IF NOT EXISTS genres(id TEXT PRIMARY KEY,name TEXT,sort TEXT);
                CREATE TABLE IF NOT EXISTS track_genres(track_id TEXT,genre_id TEXT,PRIMARY KEY(track_id,genre_id));
                CREATE TABLE IF NOT EXISTS play_receipts(id TEXT PRIMARY KEY,message TEXT,created REAL);
                CREATE TABLE IF NOT EXISTS catalog_meta(key TEXT PRIMARY KEY,value TEXT);
                CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id,disc,track);
                CREATE INDEX IF NOT EXISTS albums_artist ON albums(artist_id,sort);
                CREATE INDEX IF NOT EXISTS artists_sort ON artists(sort);
                CREATE INDEX IF NOT EXISTS genre_tracks ON track_genres(genre_id,track_id);
            """)
            db.commit()
        self.path.chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def summary(self):
        with closing(self.connect()) as db:
            result = {
                t: db.execute("SELECT count(*) FROM " + t).fetchone()[0]
                for t in ["tracks", "artists", "albums", "genres"]
            }
            result["headers_indexed"] = db.execute(
                "SELECT count(*) FROM tracks WHERE file_tags!='{}' AND coalesce(json_extract(file_tags,'$._unavailable'),0)=0"
            ).fetchone()[0]
            result.update(dict(db.execute("SELECT key,value FROM catalog_meta")))
        return {
            **result,
            "syncing": self.syncing,
            "progress": self.progress,
            "error": self.error,
        }

    def sync(self, config, force=False):
        if not self.sync_lock.acquire(blocking=False):
            return False
        self.syncing = True
        self.progress = "Reading MPD catalog"
        try:
            source = Path(
                config.get("mpd", {}).get(
                    "enrichment_db", ".runtime/music-enrichment.sqlite"
                )
            )
            source_sig = tuple(
                (p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None
                for p in [source, Path(str(source) + "-wal")]
            )
            with MPD(config) as mpd:
                stats = dict(mpd.command("stats"))
                fingerprint = (stats.get("db_update"), stats.get("songs"), source_sig)
                if not force and fingerprint == self.fingerprint:
                    return False
                records = mpd_tracks(mpd.command("listallinfo"))
            if not records:
                raise OSError(
                    "MPD returned an empty library; retaining existing catalog"
                )
            saved = {}
            if source.exists():
                with closing(
                    sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=10)
                ) as db:
                    saved = {
                        u: json.loads(r)
                        for u, r in db.execute("SELECT uri,result FROM tracks")
                    }
            root = Path(
                config.get("mpd", {}).get("music_directory", "/srv/music")
            ).resolve()
            self.music_root = str(root)
            cue_cache, virtual = {}, {}
            for tags in records:
                uri = first(tags, "file")
                if safe_uri(uri):
                    reference = cue_reference(root, uri, cue_cache)
                    if reference:
                        virtual[uri] = reference
            containers = {
                str(Path(r["audio_path"]).relative_to(root)) for r in virtual.values()
            }
            tracks, albums, artists, genres, memberships = [], {}, {}, {}, []
            with closing(self.connect()) as db:
                old = {
                    r["uri"]: dict(r)
                    for r in db.execute(
                        "SELECT uri,file_signature,file_tags,embedded,tags,enrichment,file_path FROM tracks"
                    )
                }
                old_art = dict(
                    db.execute(
                        "SELECT t.uri,a.art_file FROM tracks t JOIN albums a ON a.id=t.album_id"
                    )
                )
            directory_art, directory_paths = {}, {}
            for index, tags in enumerate(records):
                self.progress = f"Cataloging {index+1}/{len(records)}"
                uri = first(tags, "file")
                if not safe_uri(uri) or uri in containers:
                    continue
                enrichment = saved.get(uri, {})
                artist = first(
                    tags, "albumartist", first(tags, "artist", "Unknown artist")
                )
                album = first(tags, "album", "Unknown album")
                title = first(tags, "title", PurePosixPath(uri).name)
                aid = identifier("artist", folded(artist))
                sort = folded(artist)
                letter = (
                    sort[:1].upper()
                    if sort[:1].isascii() and sort[:1].isalpha()
                    else "#"
                )
                artists.setdefault(aid, (aid, artist, sort, letter))
                physical_uri = uri.split(".cue/")[0] + ".cue" if ".cue/" in uri else uri
                directory = str(PurePosixPath(physical_uri).parent)
                album_dir = re.sub(
                    r"/(?:cd|disc|disk)[ _-]*\d+$", "", directory, flags=re.I
                )
                album_key = "|".join(
                    [aid, folded(album), album_dir, first(tags, "musicbrainz_albumid")]
                )
                bid = identifier("album", album_key)
                tid = identifier("track", uri)
                if directory not in directory_art and not force and uri in old_art:
                    directory_art[directory] = old_art[uri]
                    directory_paths[directory] = root / directory
                if directory not in directory_art:
                    folder = (root / directory).resolve()
                    art = ""
                    directory_paths[directory] = folder
                    if folder.is_relative_to(root):
                        try:
                            files = {
                                p.name.lower(): p
                                for p in folder.iterdir()
                                if p.is_file()
                            }
                            art = next(
                                (
                                    str(files[n])
                                    for n in [
                                        "cover.jpg",
                                        "folder.jpg",
                                        "cover.png",
                                        "folder.png",
                                        "front.jpg",
                                        "front.png",
                                        "cover.jpeg",
                                        "folder.jpeg",
                                        "cover.webp",
                                    ]
                                    if n in files
                                ),
                                "",
                            )
                        except OSError:
                            pass
                    directory_art[directory] = art
                art = directory_art[directory]
                if not art:
                    candidate = Path(
                        enrichment.get("cover", {}).get("file", "/nonexistent")
                    )
                    allowed = source.parent / "covers"
                    if (
                        candidate.is_absolute()
                        and candidate.resolve().is_relative_to(allowed.resolve())
                        and candidate.is_file()
                    ):
                        art = str(candidate.resolve())
                albums.setdefault(
                    bid,
                    [
                        bid,
                        aid,
                        album,
                        first(tags, "date"),
                        folded(album),
                        album_dir,
                        tid,
                        art,
                        folded(artist + " " + album),
                    ],
                )
                if art and not albums[bid][7]:
                    albums[bid][7] = art
                    albums[bid][6] = tid
                if uri in virtual:
                    tags["_cue"] = virtual[uri]
                path = (
                    Path(virtual[uri]["audio_path"])
                    if uri in virtual
                    else directory_paths[directory] / PurePosixPath(physical_uri).name
                )
                if not path.is_relative_to(root):
                    continue
                previous = old.get(uri, {})
                # MPD already supplies modification times; do not issue thousands
                # of CIFS stats in the browse index. Actual size/ns-mtime are read
                # with the additional file tags, independently of this snapshot.
                signature = json.dumps(
                    [
                        first(tags, "last-modified"),
                        enrichment.get(
                            "currentSignature", enrichment.get("sourceSignature")
                        ),
                        first(tags, "format"),
                        first(tags, "duration"),
                    ]
                )
                same = previous.get("file_signature") == signature and signature
                track_genres = tags.get("genre") or ["Uncategorized"]
                for genre in track_genres:
                    genre = genre.strip() or "Uncategorized"
                    gid = identifier("genre", folded(genre))
                    genres.setdefault(gid, (gid, genre, folded(genre)))
                    memberships.append((tid, gid))
                tracks.append(
                    (
                        tid,
                        uri,
                        bid,
                        first(tags, "artist", artist),
                        title,
                        number(first(tags, "disc")),
                        number(first(tags, "track")),
                        float(first(tags, "duration", first(tags, "time", "0"))),
                        first(tags, "format"),
                        folded(" ".join([artist, album, title, *track_genres])),
                        json.dumps(tags),
                        json.dumps(enrichment),
                        str(path),
                        signature,
                        previous.get("file_tags", "{}") if same else "{}",
                        previous.get("embedded", 0) if same else 0,
                    )
                )
            if not tracks:
                raise OSError("No eligible library tracks")
            # Readers keep the preceding committed generation until this is complete.
            with closing(self.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                latest = {
                    r["id"]: r
                    for r in db.execute(
                        "SELECT id,file_signature,file_tags,embedded FROM tracks"
                    )
                }
                tracks = [
                    (
                        (*r[:14], latest[r[0]]["file_tags"], latest[r[0]]["embedded"])
                        if r[0] in latest and latest[r[0]]["file_signature"] == r[13]
                        else r
                    )
                    for r in tracks
                ]
                for table in ["track_genres", "tracks", "albums", "artists", "genres"]:
                    db.execute("DELETE FROM " + table)
                db.executemany("INSERT INTO artists VALUES(?,?,?,?)", artists.values())
                db.executemany(
                    "INSERT INTO albums VALUES(?,?,?,?,?,?,?,?,?)", albums.values()
                )
                db.executemany("INSERT INTO genres VALUES(?,?,?)", genres.values())
                db.executemany(
                    "INSERT INTO tracks VALUES(" + ",".join(["?"] * 16) + ")", tracks
                )
                db.executemany(
                    "INSERT OR IGNORE INTO track_genres VALUES(?,?)", memberships
                )
                db.execute(
                    "INSERT OR REPLACE INTO catalog_meta VALUES(?,?)",
                    ("updated", str(time.time())),
                )
            self.fingerprint = fingerprint
            self.error = ""
            return True
        except Exception:
            self.error = "Library refresh unavailable; showing the last saved catalog"
            return False
        finally:
            self.syncing = False
            self.progress = ""
            self.sync_lock.release()

    def scan_tags(self):
        """Read changed file headers at low concurrency; never decode/write audio."""
        import mutagen
        from concurrent.futures import ThreadPoolExecutor

        with closing(self.connect()) as db:
            records = db.execute(
                """SELECT id,file_path,file_signature FROM tracks
                WHERE file_tags='{}' OR (json_extract(file_tags,'$._unavailable')=1
                AND coalesce(json_extract(file_tags,'$._retry_after'),0) < ?)
                LIMIT 96""",
                (time.time(),),
            ).fetchall()

        def read(path):
            try:
                resolved = Path(path).resolve()
                allowed = Path(getattr(self, "music_root", "/srv/music")).resolve()
                if not resolved.is_relative_to(allowed):
                    raise ValueError("Music path leaves the configured root")
                stat = resolved.stat()
                audio = mutagen.File(path)
                tags, embedded = {}, False
                if audio is not None:
                    for key, value in (audio.tags or {}).items():
                        if key.lower().startswith("apic") or key.lower() in {
                            "covr",
                            "metadata_block_picture",
                            "coverart",
                        }:
                            embedded = True
                            tags[str(key)] = {"artwork": True}
                        else:
                            tags[str(key)] = json_tag(value)
                    embedded = embedded or bool(getattr(audio, "pictures", []))
                    tags["_technical"] = {
                        k: json_tag(getattr(audio.info, k, None))
                        for k in [
                            "length",
                            "bitrate",
                            "sample_rate",
                            "channels",
                            "bits_per_sample",
                        ]
                    }
                tags["_file"] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
                return path, json.dumps(tags), int(embedded)
            except Exception:
                return (
                    path,
                    json.dumps(
                        {"_unavailable": True, "_retry_after": time.time() + 300}
                    ),
                    0,
                )

        paths = list(dict.fromkeys(r["file_path"] for r in records))
        with ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="music-tag-read"
        ) as pool:
            results = {
                path: (tags, embedded) for path, tags, embedded in pool.map(read, paths)
            }
        with closing(self.connect()) as db, db:
            db.executemany(
                "UPDATE tracks SET file_tags=?,embedded=? WHERE id=? AND file_signature=?",
                [
                    (*results[r["file_path"]], r["id"], r["file_signature"])
                    for r in records
                ],
            )
            db.execute("""UPDATE albums SET representative=coalesce(
                (SELECT id FROM tracks WHERE tracks.album_id=albums.id AND embedded=1 ORDER BY disc,track LIMIT 1), representative)
                WHERE art_file=''""")

    def row(self, kind, key):
        if kind not in {"tracks", "albums", "artists", "genres"}:
            raise ValueError("Invalid entity")
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM " + kind + " WHERE id=?", (key,)).fetchone()
        if row is None:
            raise ValueError("Library item no longer available")
        return dict(row)

    def thumbnail(self, album_id, config):
        """Durable on-demand thumbnails survive restart and the small player cache."""
        from PIL import Image, ImageOps

        try:
            from .artwork import read_mpd_picture
        except ImportError:
            from artwork import read_mpd_picture

        album = self.row("albums", album_id)
        track = self.row("tracks", album["representative"])
        stamp = identifier(
            "art",
            json.dumps(["thumb-v2-320", album["art_file"], track["file_signature"]]),
        )
        directory = self.path.parent / "music-thumbnails"
        directory.mkdir(exist_ok=True)
        target = directory / (album_id + "-" + stamp + ".jpg")
        if target.exists():
            return target.read_bytes()
        # Independent albums can load concurrently; duplicate requests share a lock.
        missing = target.with_suffix(".missing")
        with self.art_locks[
            int(album_id[:8], 16) % len(self.art_locks)
        ], self.art_slots:
            if missing.exists() and time.time() - missing.stat().st_mtime < 300:
                raise ValueError("Artwork unavailable")
            if target.exists():
                return target.read_bytes()
            body = None
            if album["art_file"]:
                p = Path(album["art_file"])
                roots = [
                    Path(
                        config.get("mpd", {}).get("music_directory", "/srv/music")
                    ).resolve(),
                    Path(
                        config.get("mpd", {}).get(
                            "enrichment_db", ".runtime/music-enrichment.sqlite"
                        )
                    ).parent.resolve()
                    / "covers",
                ]
                try:
                    if (
                        any(p.resolve().is_relative_to(r) for r in roots)
                        and p.stat().st_size <= 5 * 1024 * 1024
                    ):
                        body = p.read_bytes()
                except OSError:
                    # A removed/moved folder cover may still have embedded art.
                    pass
            if body is None:
                for method in ["readpicture", "albumart"]:
                    try:
                        result = read_mpd_picture(config, track["uri"], method)
                        if result:
                            body = result[0]
                            break
                    except (OSError, ValueError):
                        pass
            if body is None:
                missing.touch(mode=0o600)
                raise ValueError("Artwork unavailable")
            with Image.open(io.BytesIO(body)) as image:
                if image.width * image.height > 30_000_000:
                    raise ValueError("Artwork too large")
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((320, 320))
                result = io.BytesIO()
                image.save(result, "JPEG", quality=82)
            payload = result.getvalue()
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(payload)
            temporary.chmod(0o600)
            temporary.replace(target)
            return payload

    def play(self, config, kind, key, mode, request_id, shuffle=False):
        """Stage additions before removing old queue items; keep request receipts.

        MPD command lists are not transactions. Record staged IDs so an add error
        can remove only our additions while leaving the old queue intact.
        """
        try:
            from . import playback
        except ImportError:
            import playback
        with playback.lock, self.play_lock:
            with closing(self.connect()) as db:
                receipt = db.execute(
                    "SELECT message FROM play_receipts WHERE id=?", (request_id,)
                ).fetchone()
            if receipt:
                return receipt[0]
            if mode not in {"replace", "append"} or kind not in {
                "album",
                "track",
                "selection",
            }:
                raise ValueError("Unsupported playback action")
            with closing(self.connect()) as db:
                if kind == "selection":
                    # IDs originate from a server-side scope query, never client URIs.
                    ids = list(dict.fromkeys(key))[:500]
                    found = (
                        {
                            r["id"]: dict(r)
                            for r in db.execute(
                                "SELECT id,uri FROM tracks WHERE id IN ("
                                + ",".join("?" for _ in ids)
                                + ")",
                                ids,
                            )
                        }
                        if ids
                        else {}
                    )
                    rows = [found[id] for id in ids if id in found]
                else:
                    rows = db.execute(
                        "SELECT uri FROM tracks WHERE "
                        + ("album_id" if kind == "album" else "id")
                        + "=? ORDER BY disc,track,uri",
                        (key,),
                    ).fetchall()
            if shuffle:
                random.SystemRandom().shuffle(rows)
            if not rows:
                raise ValueError("No playable tracks")
            added = []
            with MPD(config) as mpd:
                before = dict(mpd.command("status"))
                old_ids = [v for k, v in mpd.command("playlistinfo") if k == "id"]
                for row in rows:
                    if not safe_uri(row["uri"]):
                        raise ValueError("Invalid library URI")
                    if not any(
                        k == "file"
                        for k, v in mpd.command("lsinfo " + quoted(row["uri"]))
                    ):
                        raise ValueError(
                            "Music file is no longer indexed; refresh library"
                        )
                if mode == 'replace' or not old_ids:
                    playback.pause_other(config, 'mpd')
                with closing(self.connect()) as db, db:
                    db.execute(
                        "INSERT INTO play_receipts VALUES(?,?,?)",
                        (
                            request_id,
                            "Playback outcome uncertain; inspect the queue before another selection",
                            time.time(),
                        ),
                    )
                try:
                    for row in rows:
                        added.append(
                            dict(mpd.command("addid " + quoted(row["uri"])))["id"]
                        )
                except Exception:
                    for song in added:
                        try:
                            mpd.command("deleteid " + song)
                        except OSError:
                            pass
                    with closing(self.connect()) as db, db:
                        db.execute(
                            "UPDATE play_receipts SET message=? WHERE id=?",
                            (
                                "Could not add music; existing queue retained",
                                request_id,
                            ),
                        )
                    raise
                # Fence the destructive phase against another controller editing MPD.
                state = dict(mpd.command("status"))
                if int(state.get("playlist", "0")) != int(
                    before.get("playlist", "0")
                ) + len(added):
                    for song in added:
                        mpd.command("deleteid " + song)
                    raise ValueError("Queue changed elsewhere; select Play again")
                # Once additions succeeded, do not repeat them after an uncertain reply.
                self.receipts[request_id] = "Playback command accepted"
                while len(self.receipts) > 256:
                    self.receipts.popitem(last=False)
                try:
                    if kind == "selection" and mode == "replace":
                        # The queue itself carries the chosen order; MPD must follow it.
                        mpd.command("random 0")
                    if mode == "replace":
                        if old_ids:
                            mpd.command(
                                "command_list_begin\n"
                                + "\n".join("deleteid " + s for s in old_ids)
                                + "\ncommand_list_end"
                            )
                        mpd.command("playid " + added[0])
                    elif not old_ids:
                        mpd.command("playid " + added[0])
                except OSError:
                    self.receipts[request_id] = (
                        "Queue updated; playback could not be confirmed"
                    )
                with closing(self.connect()) as db, db:
                    db.execute(
                        "UPDATE play_receipts SET message=? WHERE id=?",
                        (self.receipts[request_id], request_id),
                    )
                    db.execute(
                        "DELETE FROM play_receipts WHERE created < ?",
                        (time.time() - 7 * 86400,),
                    )
                return self.receipts[request_id]


_catalog = None
_catalog_lock = threading.Lock()


def catalog():
    global _catalog
    with _catalog_lock:
        if _catalog is None:
            _catalog = Catalog(os.environ.get("DASHBOARD_MUSIC_DB"))
        return _catalog


_worker_started = False


def start_catalog(config):
    """A daemon isolates slow NAS/header reads from HTTP and provider refreshes."""

    global _worker_started
    if _worker_started:
        return
    _worker_started = True

    def run():
        while True:
            settings = config()
            if enabled(settings, "mpd"):
                catalog().sync(settings)
            time.sleep(60)

    def headers():
        while True:
            try:
                if not enabled(config(), "mpd"):
                    time.sleep(5)
                    continue
                c = catalog()
                c.scan_tags()
                with closing(c.connect()) as db:
                    pending = db.execute(
                        "SELECT count(*) FROM tracks WHERE file_tags='{}'"
                    ).fetchone()[0]
                time.sleep(1 if pending else 60)
            except Exception:
                time.sleep(60)

    threading.Thread(target=headers, name="music-library-headers", daemon=True).start()
    thread = threading.Thread(target=run, name="music-library-index", daemon=True)
    thread.start()
