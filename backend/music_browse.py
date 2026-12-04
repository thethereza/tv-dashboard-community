"""Backend-authored native library pages and bounded, stateless navigation."""

import base64
from contextlib import closing
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from urllib.parse import quote
from pydantic import BaseModel, Field

try:
    from .music_library import catalog, folded, MPD
    from .protocol import Screen, Panel
    from .widgets import WidgetContent
except ImportError:
    from music_library import catalog, folded, MPD
    from protocol import Screen, Panel
    from widgets import WidgetContent

PAGE = 72


class BrowseState(BaseModel):
    source: str = "mpd"
    view: str = "home"
    genre: str = ""
    artist: str = ""
    album: str = ""
    playlist: str = ""
    search_type: str = "track"
    query: str = Field(default="", max_length=256)
    offset: int = Field(default=0, ge=0, le=100000)

    def screen_id(self):
        data = self.model_dump(exclude_defaults=True)
        return "library:" + base64.urlsafe_b64encode(
            json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
        ).decode().rstrip("=")


class LibraryTile(BaseModel):
    id: str
    title: str
    subtitle: str = ""
    image_url: str = ""
    action_id: str
    kind: str


class LibraryContent(WidgetContent):
    view: str
    tiles: list[LibraryTile] = Field(default_factory=list)
    alphabet: list[dict] = Field(default_factory=list)
    buttons: list[dict] = Field(default_factory=list)
    secondary_buttons: list[dict] = Field(default_factory=list)
    breadcrumbs: str = ""
    total: int = 0
    offset: int = 0
    page_size: int = PAGE
    previous_action: str = ""
    next_action: str = ""
    next_screen: str = ""
    generation: str = ""
    query: str = ""
    art_url: str = ""
    description: str = ""
    message: str = ""
    now_playing: str = ""
    now_action: str = "music"
    next_track_action: str = "skip"
    pause_action: str = "pause"
    track_ids: list[str] = Field(default_factory=list)


def decode(screen_id):
    try:
        raw = screen_id.removeprefix("library:")
        if not screen_id.startswith("library:") or len(raw) > 2048:
            raise ValueError()
        state = BrowseState.model_validate_json(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        )
        if state.source not in {"mpd", "spotify"}:
            raise ValueError()
        views = {"home", "genres", "artists", "albums", "album", "search"}
        if state.source == "spotify":
            views = {"home", "playlists", "playlist", "liked", "artists", "albums", "album", "search"}
        if state.view not in views or state.search_type not in {"track", "album", "artist", "playlist"}:
            raise ValueError()
        pattern = "[A-Za-z0-9]{22}" if state.source == "spotify" else "[0-9a-f]{24}"
        for value in [state.genre, state.artist, state.album, state.playlist]:
            if value and not re.fullmatch(pattern, value):
                raise ValueError()
        return state
    except Exception:
        raise ValueError("Invalid library page") from None


def goto(state):
    # Action IDs stay small even for a long dictated query. Page controls use value
    # from the current screen instead of embedding a query in an action identifier.
    return state.screen_id()


def parent(state):
    if state.view == "album":
        return state.model_copy(update={"view": "albums", "album": "", "offset": 0})
    if state.view == "albums":
        return state.model_copy(
            update={"view": "artists", "artist": "", "album": "", "offset": 0}
        )
    if state.view == "artists" and state.genre:
        return BrowseState(view="genres")
    return BrowseState()


def art(album):
    return "/artwork/library/" + album if album else ""


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def render(state, theme, config, message=""):
    if state.source == "spotify":
        try:
            from .spotify_browse import render as spotify_render
        except ImportError:
            from spotify_browse import render as spotify_render
        return spotify_render(state, theme, config, message)
    c = catalog()
    summary = c.summary()
    title = "Your music"
    data = LibraryContent(
        view=state.view,
        query=state.query,
        offset=state.offset,
        message=message or summary["error"],
    )
    data.generation = summary.get("updated", "")
    data.buttons = [
        {"label": "Home", "action_id": "library:home"},
        {"label": "Genres", "action_id": goto(BrowseState(view="genres"))},
        {"label": "Artists", "action_id": goto(BrowseState(view="artists"))},
        {"label": "Search", "action_id": goto(BrowseState(view="search"))},
    ]
    data.buttons.append({"label": "Refresh", "action_id": "library:refresh"})
    data.secondary_buttons = [
        {"label": "Play sequentially", "action_id": "library:play-selection"},
        {"label": "Shuffle play", "action_id": "library:play-shuffle"},
        {"label": "Add to queue", "action_id": "library:add-selection"},
    ]
    if state.view == "home":
        data.tiles = [
            LibraryTile(
                id=v,
                title=t,
                subtitle=sub,
                action_id=goto(BrowseState(view=v)),
                kind="navigation",
            )
            for v, t, sub in [
                (
                    "genres",
                    "Explore genres",
                    f"{summary['genres']} genres · Find your mood",
                ),
                ("artists", "Your artists", f"{summary['artists']} artists · A–Z"),
                (
                    "search",
                    "Find something",
                    f"{summary['tracks']:,} tracks · Speak or type",
                ),
            ]
        ]
        with closing(c.connect()) as db:
            previews = rows(
                db,
                "SELECT id FROM albums WHERE art_file!='' GROUP BY artist_id ORDER BY artist_id LIMIT 3",
            )
        for tile, preview in zip(data.tiles, previews):
            tile.image_url = art(preview["id"])
        data.total = 3
        data.description = (
            f"{summary['albums']:,} albums · {summary['tracks']:,} tracks"
        )
    else:
        with closing(c.connect()) as db:
            genre_where = ""
            args = []
            if state.genre:
                genre = c.row("genres", state.genre)
                data.breadcrumbs = genre["name"]
                genre_where = " AND EXISTS(SELECT 1 FROM tracks gt JOIN track_genres g ON g.track_id=gt.id WHERE gt.album_id=b.id AND g.genre_id=?)"
                args = [state.genre]
            if state.view == "genres":
                title = "Explore genres"
                entries = rows(
                    db,
                    """SELECT g.*,count(DISTINCT t.album_id) count,
                    min(t.album_id) cover FROM genres g JOIN track_genres x ON x.genre_id=g.id
                    JOIN tracks t ON t.id=x.track_id GROUP BY g.id ORDER BY g.sort,g.id""",
                )
                data.tiles = [
                    LibraryTile(
                        id=r["id"],
                        title=r["name"],
                        subtitle=f"{r['count']} albums",
                        image_url=art(r["cover"]),
                        action_id=goto(BrowseState(view="artists", genre=r["id"])),
                        kind="genre",
                    )
                    for r in entries
                ]
            elif state.view == "artists":
                title = "Your artists"
                entries = rows(
                    db,
                    """SELECT a.*,count(DISTINCT b.id) count,
                    coalesce(min(CASE WHEN b.art_file!='' OR EXISTS(SELECT 1 FROM tracks et WHERE et.album_id=b.id AND et.embedded=1) THEN b.id END),min(b.id)) cover
                    FROM artists a JOIN albums b ON b.artist_id=a.id WHERE 1=1"""
                    + genre_where
                    + " GROUP BY a.id ORDER BY a.sort,a.id",
                    args,
                )
                data.alphabet = []
                for i, r in enumerate(entries):
                    if not any(x["letter"] == r["letter"] for x in data.alphabet):
                        data.alphabet.append(
                            {
                                "letter": r["letter"],
                                "offset": i,
                                "action_id": "library:letter:" + r["letter"],
                            }
                        )
                data.tiles = [
                    LibraryTile(
                        id=r["id"],
                        title=r["name"],
                        subtitle=f"{r['count']} albums",
                        image_url=art(r["cover"]),
                        action_id=goto(
                            BrowseState(
                                view="albums", genre=state.genre, artist=r["id"]
                            )
                        ),
                        kind="artist",
                    )
                    for r in entries
                ]
            elif state.view == "albums":
                artist = c.row("artists", state.artist)
                title = artist["name"]
                data.breadcrumbs = (
                    data.breadcrumbs + " / " if data.breadcrumbs else ""
                ) + artist["name"]
                entries = rows(
                    db,
                    "SELECT b.*,a.name artist FROM albums b JOIN artists a ON a.id=b.artist_id WHERE b.artist_id=?"
                    + genre_where
                    + " ORDER BY b.year DESC,b.sort,b.id",
                    [state.artist] + args,
                )
                data.tiles = [
                    LibraryTile(
                        id=r["id"],
                        title=r["title"],
                        subtitle=r["year"][:4] or "Album",
                        image_url=art(r["id"]),
                        action_id=goto(
                            BrowseState(
                                view="album",
                                genre=state.genre,
                                artist=state.artist,
                                album=r["id"],
                            )
                        ),
                        kind="album",
                    )
                    for r in entries
                ]
            elif state.view == "album":
                album = c.row("albums", state.album)
                artist = c.row("artists", album["artist_id"])
                title = album["title"]
                entries = rows(
                    db,
                    "SELECT * FROM tracks WHERE album_id=? ORDER BY disc,track,uri",
                    (state.album,),
                )
                data.art_url = art(state.album)
                data.breadcrumbs = artist["name"]
                data.description = " · ".join(
                    x
                    for x in [
                        artist["name"],
                        album["year"][:4],
                        str(len(entries)) + " tracks",
                        str(round(sum(r["duration"] for r in entries) / 60)) + " min",
                    ]
                    if x
                )
                data.tiles = [
                    LibraryTile(
                        id=r["id"],
                        title=r["title"],
                        subtitle=f"{r['disc'] or 1}.{r['track'] or i+1:02d}   {r['artist']}   {int(r['duration'])//60}:{int(r['duration'])%60:02d}",
                        action_id="library:play-track:" + r["id"],
                        kind="track",
                    )
                    for i, r in enumerate(entries)
                ]
            elif state.view == "search":
                title = "Find your music"
                data.description = "Select Search phrase, open the keyboard, then hold the remote microphone button."
                data.secondary_buttons += [
                    {
                        "label": state.query or "Search phrase · Speak or type",
                        "action_id": "library:input",
                    }
                ]
                entries = []
                if state.query.strip():
                    needle = (
                        "%"
                        + folded(state.query.strip())
                        .replace("!", "!!")
                        .replace("%", "!%")
                        .replace("_", "!_")
                        + "%"
                    )
                    for r in rows(
                        db,
                        "SELECT a.*,coalesce(min(CASE WHEN b.art_file!='' OR EXISTS(SELECT 1 FROM tracks et WHERE et.album_id=b.id AND et.embedded=1) THEN b.id END),min(b.id)) cover FROM artists a JOIN albums b ON b.artist_id=a.id WHERE a.sort LIKE ? ESCAPE '!' GROUP BY a.id ORDER BY a.sort",
                        (needle,),
                    ):
                        entries.append(
                            LibraryTile(
                                id="artist-" + r["id"],
                                title=r["name"],
                                subtitle="Artist",
                                image_url=art(r["cover"]),
                                action_id=goto(
                                    BrowseState(view="albums", artist=r["id"])
                                ),
                                kind="artist",
                            )
                        )
                    for r in rows(
                        db,
                        "SELECT b.*,a.name artist FROM albums b JOIN artists a ON a.id=b.artist_id WHERE b.search LIKE ? ESCAPE '!' ORDER BY b.sort",
                        (needle,),
                    ):
                        entries.append(
                            LibraryTile(
                                id="album-" + r["id"],
                                title=r["title"],
                                subtitle=r["artist"] + " · Album",
                                image_url=art(r["id"]),
                                action_id=goto(
                                    BrowseState(
                                        view="album",
                                        artist=r["artist_id"],
                                        album=r["id"],
                                    )
                                ),
                                kind="album",
                            )
                        )
                    for r in rows(
                        db,
                        "SELECT * FROM tracks WHERE search LIKE ? ESCAPE '!' ORDER BY title,id",
                        (needle,),
                    ):
                        entries.append(
                            LibraryTile(
                                id=r["id"],
                                title=r["title"],
                                subtitle=r["artist"] + " · Song",
                                image_url=art(r["album_id"]),
                                action_id="library:play-track:" + r["id"],
                                kind="track",
                            )
                        )
                data.tiles = entries
            data.total = len(data.tiles)
            if state.view != "album":
                data.tiles = data.tiles[state.offset : state.offset + PAGE]
            if state.offset:
                data.previous_action = "library:previous"
            if state.view != "album" and state.offset + PAGE < data.total:
                data.next_action = "library:next"
                data.next_screen = state.model_copy(
                    update={"offset": state.offset + PAGE}
                ).screen_id()
    try:
        if __package__:
            from .providers import content
        else:
            from providers import content

        music = content.get("mpd")["data"]
        data.now_playing = (
            music.get("title", "No track selected") + " — " + music.get("artist", "")
        )
    except Exception:
        data.now_playing = "MPD music library"
    if summary["tracks"] == 0:
        data.message = (
            "Building your music library…"
            if summary["syncing"]
            else "Library unavailable · Check the music mount and MPD"
        )
    return Screen(
        id=state.screen_id(),
        title=title,
        subtitle=data.breadcrumbs or "MPD · Your personal collection",
        badge="MUSIC LIBRARY",
        clock=datetime.now(ZoneInfo(config.get("timezone", "UTC")))
        .strftime("%I:%M")
        .lstrip("0"),
        theme=theme,
        columns=1,
        detail=True,
        background=os.environ.get(
            "DASHBOARD_BACKGROUND", config.get("background", "solid")
        ),
        panels=[
            Panel(
                id="library",
                title=title,
                type="music_library",
                action_id="library",
                data=data,
            )
        ],
    )


def selection(state, shuffled=False):
    """Expand the current logical page into distinct playable tracks, bounded at 500.

    Artist/genre lists include their descendants. Search unions matched artists,
    albums and songs; SQL EXISTS avoids queuing a matching song multiple times.
    """
    clauses, args = [], []
    if state.genre:
        clauses.append(
            "EXISTS(SELECT 1 FROM track_genres g WHERE g.track_id=t.id AND g.genre_id=?)"
        )
        args.append(state.genre)
    if state.artist:
        clauses.append("b.artist_id=?")
        args.append(state.artist)
    if state.album:
        clauses.append("t.album_id=?")
        args.append(state.album)
    if state.view == "search":
        if not state.query.strip():
            raise ValueError("Enter a search phrase first")
        needle = (
            "%"
            + folded(state.query.strip())
            .replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
            + "%"
        )
        clauses.append(
            "(a.sort LIKE ? ESCAPE '!' OR b.search LIKE ? ESCAPE '!' OR t.search LIKE ? ESCAPE '!')"
        )
        args.extend([needle] * 3)
    order = "random()" if shuffled else "a.sort,b.sort,b.id,t.disc,t.track,t.uri"
    with closing(catalog().connect()) as db:
        return [
            r[0]
            for r in db.execute(
                "SELECT t.id FROM tracks t JOIN albums b ON b.id=t.album_id JOIN artists a ON a.id=b.artist_id"
                + (" WHERE " + " AND ".join(clauses) if clauses else "")
                + " ORDER BY "
                + order
                + " LIMIT 500",
                args,
            )
        ]


def action_source(action, config):
    for identifier in (action.action_id, action.screen_id):
        if identifier.startswith("library:"):
            try:
                return decode(identifier).source
            except ValueError:
                pass
    return config.get("music_source", "mpd")


def handle(action, theme, config):
    target = None
    if action.action_id.startswith("library:"):
        try:
            target = decode(action.action_id)
        except ValueError:
            pass
    current = decode(action.screen_id) if action.screen_id.startswith("library:") else None
    if ((current and current.source == "spotify") or (target and target.source == "spotify") or
        (action.action_id == "music:browse" and config.get("music_source") == "spotify")):
        try:
            from .spotify_browse import handle as spotify_handle
        except ImportError:
            from spotify_browse import handle as spotify_handle
        return spotify_handle(action, theme, config)
    state = (
        decode(action.screen_id)
        if action.screen_id.startswith("library:")
        else BrowseState()
    )
    name = action.action_id
    message = ""
    if name == "library:home":
        try:
            from .app import screen
        except ImportError:
            from app import screen
        return screen()
    if name in {
        "library:play-selection",
        "library:play-shuffle",
        "library:add-selection",
    }:
        ids = selection(state, shuffled=name == "library:play-shuffle")
        message = catalog().play(
            config,
            "selection",
            ids,
            "append" if name == "library:add-selection" else "replace",
            action.request_id,
            shuffle=name == "library:play-shuffle",
        )
    elif name == "back":
        if state.view == "home":
            return None
        state = parent(state)
    elif name in {"library:pause", "library:skip"}:
        try:
            from .music_sources import control
        except ImportError:
            from music_sources import control
        control(config, "mpd", "pause" if name.endswith("pause") else "skip")
    elif name == "library:return":
        state = decode(action.value)
    elif name == "library:refresh":
        import threading

        threading.Thread(
            target=catalog().sync, args=(config, True), daemon=True
        ).start()
        message = "Refreshing your music library…"
    elif name == "music:browse":
        state = BrowseState()
    elif name == "library:input":
        query = action.value
        if not isinstance(query, str) or not 0 < len(query.strip()) <= 256:
            raise ValueError("Enter a search phrase (up to 256 characters)")
        state = BrowseState(view="search", query=query.strip())
    elif name in {"library:next", "library:previous"}:
        state = state.model_copy(
            update={
                "offset": max(
                    0, state.offset + (PAGE if name.endswith("next") else -PAGE)
                )
            }
        )
    elif name.startswith("library:letter:"):
        letter = name.removeprefix("library:letter:")
        if state.view != "artists" or not re.fullmatch("[A-Z#]", letter):
            raise ValueError("Invalid alphabet jump")
        # Render once at the start to compute the global position, then fetch its page.
        start = render(state.model_copy(update={"offset": 0}), theme, config)
        alphabet = start.panels[0].data["alphabet"]
        position = next((r["offset"] for r in alphabet if r["letter"] == letter), None)
        if position is None:
            raise ValueError("No artists for that letter")
        state = state.model_copy(update={"offset": position})
    elif name.startswith(
        ("library:play-album:", "library:add-album:", "library:play-track:")
    ):
        operation, key = name.rsplit(":", 1)
        message = catalog().play(
            config,
            "track" if operation.endswith("track") else "album",
            key,
            "append" if operation == "library:add-album" else "replace",
            action.request_id,
        )
    elif name.startswith("library:"):
        state = decode(name)
    else:
        raise ValueError("Unknown library action")
    return render(state, theme, config, message)
