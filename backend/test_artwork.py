import io

try:
    from . import artwork
except ImportError:
    import artwork


def test_mpd_binary_artwork_assembles_chunks_with_embedded_newline(monkeypatch):
    body = b"\xff\xd8\xffab\ncd"
    reply = b"OK MPD 0.24\n"
    for chunk in [body[:4], body[4:]]:
        reply += b"size: 8\ntype: image/jpeg\nbinary: 4\n" + chunk + b"\nOK\n"

    class File:
        def __init__(self):
            self.input = io.BytesIO(reply)
            self.commands = []

        def readline(self, *a):
            return self.input.readline(*a)

        def read(self, n):
            return self.input.read(n)

        def write(self, b):
            self.commands.append(b)

        def flush(self):
            pass

    file = File()

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def settimeout(self, n):
            pass

        def makefile(self, *a):
            return file

    monkeypatch.setattr(artwork.socket, "create_connection", lambda *a, **kw: Socket())
    assert artwork.read_mpd_picture({"mpd": {"enabled": True}}, "Artist/Track.flac", "readpicture") == (
        body,
        "image/jpeg",
    )
    assert file.commands == [
        b'readpicture "Artist/Track.flac" 0\n',
        b'readpicture "Artist/Track.flac" 4\n',
    ]


def test_folder_cover_fallback_is_cached_and_restricts_paths(monkeypatch, tmp_path):
    album = tmp_path / "Album"
    album.mkdir()
    song = album / "Track.flac"
    song.write_bytes(b"audio")
    body = b"\xff\xd8\xffjpeg"
    (album / "folder.jpg").write_bytes(body)
    cfg = {"mpd": {"music_directory": str(tmp_path)}}
    monkeypatch.setattr(artwork, "read_mpd_picture", lambda *a: None)
    artwork.cache.clear()
    url = artwork.artwork_url(cfg, "Album/Track.flac")
    assert url.startswith("/artwork/mpd/")
    assert artwork.cached_artwork(url.rsplit("/", 1)[1]) == (body, "image/jpeg")
    assert artwork.folder_picture(cfg, "../outside.flac") is None
    assert artwork.folder_picture(cfg, "https://example.org/audio") is None
