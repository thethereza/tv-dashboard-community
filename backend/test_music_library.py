"""Catalog reconciliation and queue semantics tested against a stateful MPD double."""

import json
from pathlib import Path
import sqlite3
from contextlib import closing
import pytest
from PIL import Image
import music_library as library
import music_browse as browse
from protocol import Action, Theme


class FakeMPD:
    songs = []
    queue = []
    version = 10
    current = None
    calls = []
    fail_uri = None
    edit_during_add = False
    next_id = 100

    def __init__(self, config):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def command(self, command):
        c = type(self)
        c.calls.append(command)
        if command == "random 0":
            return []
        if command == "stats":
            return [("db_update", "1"), ("songs", str(len(c.songs)))]
        if command == "listallinfo":
            return [
                pair
                for tags in c.songs
                for pair in [("file", tags["file"][0])]
                + [(k, v) for k, vs in tags.items() if k != "file" for v in vs]
            ]
        if command == "status":
            return [("playlist", str(c.version)), ("playlistlength", str(len(c.queue)))]
        if command == "playlistinfo":
            return [("id", q[0]) for q in c.queue]
        if command.startswith("lsinfo "):
            uri = json.loads(command[7:])
            return [("file", uri)] if any(s["file"] == [uri] for s in c.songs) else []
        if command.startswith("addid "):
            uri = json.loads(command[6:])
            if uri == c.fail_uri:
                raise OSError("add failed")
            c.next_id += 1
            id = str(c.next_id)
            c.queue.append((id, uri))
            c.version += 1
            if c.edit_during_add:
                c.version += 1
            return [("id", id)]
        if command.startswith("deleteid "):
            id = command[9:]
            c.queue = [q for q in c.queue if q[0] != id]
            c.version += 1
            return []
        if command.startswith("playid "):
            c.current = command[7:]
            return []
        if command.startswith("command_list_begin\n"):
            for cmd in command.splitlines()[1:-1]:
                self.command(cmd)
            return []
        raise AssertionError(command)


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    root = tmp_path / "music"
    root.mkdir()
    folder = root / "Björk" / "One"
    folder.mkdir(parents=True)
    Image.new("RGB", (80, 80), "blue").save(folder / "cover.jpg")

    def song(uri, title, track, genre="Electronic"):
        return {
            "file": [uri],
            "artist": ["Björk"],
            "albumartist": ["Björk"],
            "album": ["One"],
            "title": [title],
            "track": [str(track)],
            "disc": ["1"],
            "duration": ["120"],
            "genre": [genre],
            "format": ["44100:16:2"],
        }

    FakeMPD.songs = [
        song("Björk/One/02.flac", "Second", 2),
        song("Björk/One/01.flac", "First", 1),
        song("Björk/One/disc.cue/track0001", "Cue song", 3),
        song(".to_delete/Björk/duplicate.flac", "Excluded", 4),
    ]
    for name in ["01.flac", "02.flac", "disc.cue"]:
        (folder / name).write_bytes(b"not real audio")
    (folder / "backing.flac").write_bytes(b"not real audio")
    (folder / "disc.cue").write_text(
        'FILE "backing.flac" WAVE\n TRACK 01 AUDIO\n INDEX 01 00:00:00\n'
    )
    source = tmp_path / "index.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE tracks(uri TEXT,result TEXT)")
        db.execute(
            "INSERT INTO tracks VALUES(?,?)",
            (
                "Björk/One/01.flac",
                json.dumps({"metadata": {"mood": "calm"}, "pendingWrites": ["mood"]}),
            ),
        )
    config = {"mpd": {"enabled": True, "music_directory": str(root), "enrichment_db": str(source)}}
    FakeMPD.queue = [("1", "old.flac")]
    FakeMPD.version = 10
    FakeMPD.current = "1"
    FakeMPD.calls = []
    FakeMPD.fail_uri = None
    FakeMPD.edit_during_add = False
    FakeMPD.next_id = 100
    monkeypatch.setattr(library, "MPD", FakeMPD)
    monkeypatch.setattr(browse, "MPD", FakeMPD)
    c = library.Catalog(tmp_path / "catalog.sqlite")
    monkeypatch.setattr(browse, "catalog", lambda: c)
    assert c.sync(config)
    c.scan_tags()
    return c, config


def album_id(c):
    with closing(c.connect()) as db:
        return db.execute("SELECT id FROM albums").fetchone()[0]


def test_catalog_reconciles_unenriched_and_virtual_tracks(catalog):
    c, _ = catalog
    assert c.summary()["tracks"] == 3
    with closing(c.connect()) as db:
        records = db.execute("SELECT * FROM tracks ORDER BY track").fetchall()
        assert [r["track"] for r in records] == [1, 2, 3]
        assert records[2]["uri"].endswith(".cue/track0001")
        assert records[2]["file_path"].endswith("backing.flac")
        assert json.loads(records[0]["enrichment"])["pendingWrites"] == ["mood"]
        assert json.loads(records[0]["tags"])["title"] == ["First"]
        assert db.execute("select count(*) from artists").fetchone()[0] == 1
        assert json.loads(records[0]["file_tags"])


def test_refresh_failure_retains_previous_catalog(catalog):
    c, config = catalog
    FakeMPD.songs = []
    assert not c.sync(config, force=True)
    assert c.summary()["tracks"] == 3 and c.summary()["error"]


def test_snapshot_unchanged_does_not_rescan(catalog):
    c, config = catalog
    FakeMPD.calls = []
    assert not c.sync(config)
    assert "listallinfo" not in FakeMPD.calls


def test_album_append_preserves_playback_and_is_idempotent_after_restart(catalog):
    c, config = catalog
    c.play(config, "album", album_id(c), "append", "append-once")
    assert [x[1] for x in FakeMPD.queue] == [
        "old.flac",
        "Björk/One/01.flac",
        "Björk/One/02.flac",
        "Björk/One/disc.cue/track0001",
    ]
    assert FakeMPD.current == "1"
    restarted = library.Catalog(c.path)
    restarted.play(config, "album", album_id(c), "append", "append-once")
    assert len(FakeMPD.queue) == 4


def test_album_replace_and_single_song(catalog):
    c, config = catalog
    c.play(config, "album", album_id(c), "replace", "album-now")
    assert len(FakeMPD.queue) == 3 and FakeMPD.current == FakeMPD.queue[0][0]
    with closing(c.connect()) as db:
        id = db.execute("SELECT id FROM tracks WHERE track=2").fetchone()[0]
    c.play(config, "track", id, "replace", "song-now")
    assert [q[1] for q in FakeMPD.queue] == ["Björk/One/02.flac"]
    assert FakeMPD.current == FakeMPD.queue[0][0]


def test_append_into_empty_queue_starts_playback(catalog):
    c, config = catalog
    FakeMPD.queue = []
    c.play(config, "album", album_id(c), "append", "empty")
    assert FakeMPD.current == FakeMPD.queue[0][0]


def test_add_failure_keeps_old_queue(catalog):
    c, config = catalog
    FakeMPD.fail_uri = "Björk/One/02.flac"
    with pytest.raises(OSError):
        c.play(config, "album", album_id(c), "replace", "failure")
    assert FakeMPD.queue == [("1", "old.flac")] and FakeMPD.current == "1"


def test_external_queue_edit_rejects_destructive_phase(catalog):
    c, config = catalog
    FakeMPD.edit_during_add = True
    with pytest.raises(ValueError):
        c.play(config, "album", album_id(c), "replace", "concurrent")
    assert FakeMPD.queue == [("1", "old.flac")] and FakeMPD.current == "1"


def test_browse_search_genre_alphabet_and_buttons(catalog):
    c, config = catalog
    artists = browse.render(browse.BrowseState(view="artists"), Theme(), config)
    data = artists.panels[0].data
    assert data["alphabet"][0]["letter"] == "B"
    artist = data["tiles"][0]["id"]
    albums = browse.render(
        browse.BrowseState(view="albums", artist=artist), Theme(), config
    )
    album = albums.panels[0].data["tiles"][0]["id"]
    detail = browse.render(
        browse.BrowseState(view="album", artist=artist, album=album), Theme(), config
    )
    assert [x["label"] for x in detail.panels[0].data["buttons"]] == [
        "Home",
        "Genres",
        "Artists",
        "Search",
        "Refresh",
    ]
    assert [x["label"] for x in detail.panels[0].data["secondary_buttons"]] == [
        "Play sequentially",
        "Shuffle play",
        "Add to queue",
    ]
    found = browse.render(
        browse.BrowseState(view="search", query="BJORK"), Theme(), config
    )
    assert {"artist", "album", "track"} <= {
        x["kind"] for x in found.panels[0].data["tiles"]
    }
    literal = browse.render(
        browse.BrowseState(view="search", query="%"), Theme(), config
    )
    assert literal.panels[0].data["total"] == 0
    genres = browse.render(browse.BrowseState(view="genres"), Theme(), config)
    assert genres.panels[0].data["tiles"][0]["title"] == "Electronic"


def test_navigation_and_query_validation(catalog):
    _, config = catalog
    state = browse.BrowseState(view="search", query="Björk")
    assert browse.decode(state.screen_id()) == state
    result = browse.handle(
        Action(
            action_id="library:input",
            screen_id=state.screen_id(),
            request_id="search",
            value="First",
        ),
        Theme(),
        config,
    )
    assert result.panels[0].data["query"] == "First"
    with pytest.raises(ValueError):
        browse.decode("library:garbage")
    with pytest.raises(ValueError):
        browse.decode(browse.BrowseState(artist="../escape").screen_id())
    with pytest.raises(ValueError):
        browse.handle(
            Action(
                action_id="library:input",
                screen_id=state.screen_id(),
                request_id="bad",
                value="x" * 257,
            ),
            Theme(),
            config,
        )


def test_thumbnail_persists_across_catalog_restarts(catalog):
    c, config = catalog
    id = album_id(c)
    b = c.thumbnail(id, config)
    assert b.startswith(b"\xff\xd8")
    c2 = library.Catalog(c.path)
    with closing(c.connect()) as db:
        p = db.execute("select art_file from albums").fetchone()[0]
    Path(p).unlink()
    assert c2.thumbnail(id, config) == b


def test_uri_and_repeated_metadata_validation():
    assert library.safe_uri("Artist/Disc/song.flac")
    for uri in ["/etc/passwd", "../../a", "http://a/b", ".to_delete/a", "x\ny"]:
        assert not library.safe_uri(uri)
    rows = library.mpd_tracks(
        [
            ("directory", "a"),
            ("file", "a/1"),
            ("artist", "A"),
            ("artist", "B"),
            ("file", "a/2"),
            ("title", "T"),
        ]
    )
    assert rows[0]["artist"] == ["A", "B"] and len(rows) == 2


def test_authenticated_native_routes_and_artwork(catalog, monkeypatch):
    import os

    os.environ.setdefault("DASHBOARD_TOKEN", "test-only-token")
    import app as server
    from fastapi.testclient import TestClient

    c, config = catalog
    monkeypatch.setattr(
        server, "configuration", lambda: {**config, "music_source": "mpd"}
    )
    monkeypatch.setattr(library, "_catalog", c)
    client = TestClient(server.app)
    headers = {"Authorization": "Bearer " + server.TOKEN}
    state = browse.BrowseState(view="artists")
    assert (
        client.get("/screen", params={"screen_id": state.screen_id()}).status_code
        == 401
    )
    response = client.get(
        "/screen", headers=headers, params={"screen_id": state.screen_id()}
    )
    assert response.status_code == 200
    assert response.json()["panels"][0]["type"] == "music_library"
    response = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "music:browse",
            "request_id": "route-browse",
            "screen_id": "music",
        },
    )
    assert response.status_code == 200 and not response.json()["open_url"]
    assert (
        client.post(
            "/actions",
            headers=headers,
            json={
                "action_id": "library:input",
                "request_id": "route-search",
                "screen_id": state.screen_id(),
                "value": "First",
            },
        ).json()["panels"][0]["data"]["total"]
        == 1
    )
    patch = client.get(
        "/widgets",
        headers=headers,
        params={"screen_id": state.screen_id(), "groups": "music"},
    ).json()
    assert not patch["panels"] and "now_playing" in patch["data_updates"]["library"]
    patch = client.get(
        "/widgets",
        headers=headers,
        params={"screen_id": state.screen_id(), "groups": "library"},
    ).json()
    assert patch["panels"][0]["type"] == "music_library"
    assert client.get("/music/library/status", headers=headers).json()["tracks"] == 3
    for operation in ["play-selection", "play-shuffle", "add-selection"]:
        reply = client.post(
            "/actions",
            headers=headers,
            json={
                "action_id": "library:" + operation,
                "request_id": "route-" + operation,
                "screen_id": state.screen_id(),
            },
        )
        assert reply.status_code == 200
        assert "accepted" in reply.json()["panels"][0]["data"]["message"]
    assert len(FakeMPD.queue) == 6
    home = client.post(
        "/actions",
        headers=headers,
        json={
            "action_id": "library:home",
            "request_id": "route-home",
            "screen_id": state.screen_id(),
        },
    )
    assert home.status_code == 200 and home.json()["id"] == "home"
    url = "/artwork/library/" + album_id(c)
    assert client.get(url).status_code == 401
    response = client.get(url, headers=headers)
    assert (
        response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    )
    assert (
        client.get("/artwork/library/not-a-library-id", headers=headers).status_code
        == 404
    )
    assert (
        client.get(
            "/screen", headers=headers, params={"screen_id": "library:invalid"}
        ).status_code
        == 400
    )


@pytest.mark.parametrize(
    "view", ["home", "genres", "artists", "albums", "album", "search"]
)
def test_bulk_scope_expands_descendants_once(catalog, view):
    c, config = catalog
    with closing(c.connect()) as db:
        artist = db.execute("SELECT id FROM artists").fetchone()[0]
        genre = db.execute("SELECT id FROM genres").fetchone()[0]
    state = browse.BrowseState(
        view=view,
        query="bjork" if view == "search" else "",
        artist=artist if view in {"albums", "album"} else "",
        album=album_id(c) if view == "album" else "",
        genre=genre if view == "artists" else "",
        offset=72,
    )
    ids = browse.selection(state)
    assert len(ids) == len(set(ids)) == 3
    c.play(config, "selection", ids, "replace", "bulk-" + view)
    assert [q[1] for q in FakeMPD.queue] == [
        s["file"][0]
        for s in sorted(FakeMPD.songs[:3], key=lambda s: int(s["track"][0]))
    ]
    original = list(FakeMPD.queue)
    c.play(config, "selection", ids, "replace", "bulk-" + view)
    assert FakeMPD.queue == original


def test_bulk_limit_filter_and_empty_search(catalog):
    c, _ = catalog
    with closing(c.connect()) as db, db:
        template = dict(db.execute("SELECT * FROM tracks LIMIT 1").fetchone())
        for i in range(510):
            row = dict(template, id=f"extra-{i}", uri=f"extra/{i}.flac")
            db.execute(
                "INSERT INTO tracks ("
                + ",".join(row)
                + ") VALUES ("
                + ",".join("?" for _ in row)
                + ")",
                list(row.values()),
            )
    for shuffled in [False, True]:
        assert (
            len(browse.selection(browse.BrowseState(view="artists"), shuffled)) == 500
        )
    assert browse.selection(browse.BrowseState(view="artists", artist="0" * 24)) == []
    with pytest.raises(ValueError, match="search phrase"):
        browse.selection(browse.BrowseState(view="search"))


def test_missing_art_is_not_retried_on_every_request(catalog, monkeypatch):
    import artwork

    c, config = catalog
    with closing(c.connect()) as db, db:
        db.execute("UPDATE albums SET art_file=''")
    calls = []
    monkeypatch.setattr(artwork, "read_mpd_picture", lambda *a: calls.append(a) or None)
    for _ in range(2):
        with pytest.raises(ValueError, match="Artwork unavailable"):
            c.thumbnail(album_id(c), config)
    assert len(calls) == 2  # Two methods on the first request, none on the second.


def test_independent_album_covers_are_not_serialized(catalog, monkeypatch):
    import artwork
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import io

    c, config = catalog
    first = album_id(c)
    # Choose a distinct lock stripe.
    second = (
        "00000002" + "0" * 16 if int(first[:8], 16) % 64 == 1 else "00000001" + "0" * 16
    )
    with closing(c.connect()) as db, db:
        row = dict(db.execute("SELECT * FROM albums WHERE id=?", (first,)).fetchone())
        row["id"] = second
        db.execute(
            "INSERT INTO albums ("
            + ",".join(row)
            + ") VALUES ("
            + ",".join("?" for _ in row)
            + ")",
            list(row.values()),
        )
        db.execute("UPDATE albums SET art_file=''")
    barrier = threading.Barrier(2)
    image = io.BytesIO()
    Image.new("RGB", (600, 600), "red").save(image, "JPEG")

    def read(*args):
        barrier.wait(timeout=3)
        return image.getvalue(), "image/jpeg"

    monkeypatch.setattr(artwork, "read_mpd_picture", read)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda id: c.thumbnail(id, config), [first, second]))
    for data in results:
        with Image.open(io.BytesIO(data)) as picture:
            assert picture.width == picture.height == 320
