"""Exercise the real MPD protocol with a silent, temporary daemon and test WAVs.

This never connects to the household player's port or edits its queue.
"""

import shutil
import socket
import subprocess
import time
import wave
import pytest
from music_library import Catalog, MPD, quoted


@pytest.mark.skipif(shutil.which("mpd") is None, reason="MPD executable unavailable")
def test_real_mpd_queue_semantics(tmp_path, monkeypatch):
    import providers
    handoffs = []
    def spotify_status(config, command='status'):
        handoffs.append(command)
        return {'connected': True, 'paused': True}
    monkeypatch.setattr(providers, 'spotify', spotify_status)
    music = tmp_path / "music"
    music.mkdir()
    for name in ["01.wav", "02.wav"]:
        with wave.open(str(music / name), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(8000)
            f.writeframes(b"\0\0" * 8000 * 3)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    configfile = tmp_path / "mpd.conf"
    configfile.write_text(f"""music_directory "{music}"
db_file "{tmp_path}/cache"
playlist_directory "{tmp_path}"
pid_file "{tmp_path}/pid"
state_file "{tmp_path}/state"
log_file "{tmp_path}/log"
bind_to_address "127.0.0.1"
port "{port}"
audio_output {{
 type "null"
 name "Silent test output"
}}
""")
    process = subprocess.Popen(
        ["mpd", "--no-daemon", str(configfile)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    config = {
        'spotify': {'enabled': True},
        "mpd": {"enabled": True,
            "host": "127.0.0.1",
            "port": port,
            "music_directory": str(music),
            "enrichment_db": str(tmp_path / "absent.sqlite"),
        }
    }
    try:
        for _ in range(100):
            try:
                with MPD(config) as m:
                    m.command("update")
                break
            except OSError:
                time.sleep(0.05)
        for _ in range(100):
            with MPD(config) as m:
                ready = dict(m.command("stats")).get("songs") == "2"
            if ready:
                break
            time.sleep(0.05)
        assert ready, "Temporary MPD did not index fixtures"
        catalog = Catalog(tmp_path / "catalog.sqlite")
        assert catalog.sync(config)
        with catalog.connect() as db:
            album = db.execute("select id from albums").fetchone()[0]
            track = db.execute("select id from tracks where uri='02.wav'").fetchone()[0]
        with MPD(config) as m:
            m.command("add " + quoted("01.wav"))
        catalog.play(config, "album", album, "append", "real-add")
        assert not handoffs, 'Appending to an existing queue must not pause Spotify'
        with MPD(config) as m:
            assert dict(m.command("status"))["playlistlength"] == "3"
        catalog.play(config, "album", album, "replace", "real-album")
        with MPD(config) as m:
            assert [v for k, v in m.command("playlistinfo") if k == "file"] == [
                "01.wav",
                "02.wav",
            ]
            assert dict(m.command("currentsong"))["file"] == "01.wav"
        catalog.play(config, "track", track, "replace", "real-song")
        handoffs_before_retry = len(handoffs)
        catalog.play(config, "track", track, "replace", "real-song")
        assert len(handoffs) == handoffs_before_retry
        with MPD(config) as m:
            assert [v for k, v in m.command("playlistinfo") if k == "file"] == [
                "02.wav"
            ]
            assert dict(m.command("currentsong"))["file"] == "02.wav"
        with catalog.connect() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM tracks ORDER BY uri")]
        with MPD(config) as m:
            m.command("random 1")
        catalog.play(config, "selection", ids, "replace", "real-bulk")
        with MPD(config) as m:
            assert dict(m.command("status"))["random"] == "0"
            assert [v for k, v in m.command("playlistinfo") if k == "file"] == [
                "01.wav",
                "02.wav",
            ]
        catalog.play(config, "selection", ids, "replace", "real-shuffle", shuffle=True)
        with MPD(config) as m:
            assert sorted(v for k, v in m.command("playlistinfo") if k == "file") == [
                "01.wav",
                "02.wav",
            ]
        before_append = len(handoffs)
        catalog.play(config, "selection", ids, "append", "real-bulk-add")
        assert len(handoffs) == before_append
        with MPD(config) as m:
            assert dict(m.command("status"))["playlistlength"] == "4"
        import music_sources

        snapshot = music_sources.mpd(config)
        assert len(snapshot["queue"]) == 4
        assert any(t["current"] for t in snapshot["queue"])
        before = [(t["id"], t["title"]) for t in snapshot["queue"]]
        # Jump to the last entry, then back to the first without changing the queue.
        for entry in [snapshot["queue"][-1], snapshot["queue"][0]]:
            before_jump = len(handoffs)
            music_sources.play_queue_entry(config, entry["id"])
            assert len(handoffs) == before_jump + 1
            assert handoffs[-1] == 'pause_only'
            fresh = music_sources.mpd(config)
            assert fresh["current_id"] == entry["id"]
            assert [(t["id"], t["title"]) for t in fresh["queue"]] == before
    finally:
        process.terminate()
        process.wait(timeout=10)
