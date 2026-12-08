"""Authenticated HTTP/WebSocket entry points for the native TV dashboard.

Screen templates and live-widget mapping return Screen objects. These handlers
coordinate navigation, side effects, privacy filtering, and retry deduplication.
"""

import asyncio
import json
import os
import secrets
import shutil
import subprocess
from urllib.parse import urlparse
from collections import OrderedDict
from pathlib import Path
try:
    from .integrations import enabled
except ImportError:
    from integrations import enabled
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Header, HTTPException
from starlette.responses import FileResponse

try:
    from .protocol import Action, ConnectedClients, DashboardEvent, Screen, Theme
    from .screens import build_screen
    from .launcher import APP_SHORTCUTS
    from .important_emails import recent_email_keys
    from .screensaver import ScreensaverConfig, screensaver_weather
except ImportError:
    from protocol import Action, ConnectedClients, DashboardEvent, Screen, Theme
    from screens import build_screen
    from launcher import APP_SHORTCUTS
    from important_emails import recent_email_keys
    from screensaver import ScreensaverConfig, screensaver_weather
from contextlib import asynccontextmanager

try:
    from .providers import content, configuration
    from .live_screen import apply_live, item_screen
except ImportError:
    from providers import content, configuration
    from live_screen import apply_live, item_screen


class ActionHistory(OrderedDict[str, Screen]):
    """Bounded response history; replay a request without repeating its side effect."""

    def remember(self, request_id: str, document: Screen) -> Screen:
        self[request_id] = document
        while len(self) > 256:
            self.popitem(last=False)
        return document


@asynccontextmanager
async def lifespan(app):
    """Run provider refreshes off the event loop and notify connected overlays."""

    async def refresh():
        while True:
            try:
                for ws in tuple(clients):
                    try:
                        await asyncio.wait_for(
                            ws.send_json(DashboardEvent(type="refresh").to_message()),
                            timeout=3,
                        )
                    except Exception:
                        clients.discard(ws)
            except Exception:
                pass  # Provider status is presented in each widget; never log private feed URLs.
            await asyncio.sleep(5)

    try:
        from .refreshing import start_workers
    except ImportError:
        from refreshing import start_workers
    try:
        from .music_library import start_catalog
    except ImportError:
        from music_library import start_catalog
    start_catalog(configuration)
    tasks = start_workers(content, configuration) + [asyncio.create_task(refresh())]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
TOKEN = os.environ.get("DASHBOARD_TOKEN", "")
if not TOKEN:
    raise RuntimeError("Set DASHBOARD_TOKEN before starting the backend")
clients = set()
completed = ActionHistory()
music_state = {"paused": False, "track": 0, "volume": 40}
PACKAGES = {shortcut.id: shortcut.package for shortcut in APP_SHORTCUTS}


def load_theme() -> Theme:
    """Reload visual tokens so theme edits appear without restarting the server."""
    return Theme.model_validate_json(Path(__file__).with_name("theme.json").read_text())


def select_music_source(config, source):
    """Persist source selection without issuing a player command."""
    try:
        from .providers import CONFIG
    except ImportError:
        from providers import CONFIG
    try:
        from tools.authorize_spotify import save_private
    except ImportError:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from tools.authorize_spotify import save_private
    config["music_source"] = source
    save_private(CONFIG, config)
    return config


def screen(detail: str | None = None) -> Screen:
    """Build an overview, an expanded widget, or a selected item detail."""
    if detail and detail.startswith("library:"):
        try:
            from .music_browse import decode, render
        except ImportError:
            from music_browse import decode, render
        try:
            current = decode(detail)
            config = configuration() or {}
            if not enabled(config, current.source):
                raise HTTPException(404, "Music provider is disabled")
            return render(current, load_theme(), config)
        except ValueError as error:
            raise HTTPException(400, str(error))
    if detail and ":" in detail:
        kind, key = detail.split(":", 1)
        if (
            kind not in {"news", "event", "email"}
            or len(key) != 16
            or any(c not in "0123456789abcdef" for c in key)
        ):
            raise HTTPException(400, "Unknown screen")
        try:
            return item_screen(
                screen({"news": "news", "event": "agenda", "email": "email"}[kind]),
                kind,
                key,
            )
        except ValueError:
            raise HTTPException(404, "Item no longer available")
    custom = os.environ.get("DASHBOARD_SCREEN_FILE")
    if custom and detail is None:
        value = json.loads(Path(custom).read_text())
        value["theme"] = load_theme()
        # Custom files historically sent every validated default over WebSocket.
        # Mark those defaults as explicitly authored to preserve that behavior.
        return Screen.model_validate(Screen.model_validate(value).model_dump())
    document = build_screen(detail, music_state, load_theme())
    return apply_live(document, detail)


def private_email_screen(screen_id: str) -> bool:
    return screen_id == "email" or screen_id.startswith("email:")


def privacy_document(document: Screen, reveal: bool = False) -> Screen:
    """Remove email before serialization, including responses from the retry cache."""
    if reveal and enabled(configuration(), "important_email"):
        return document
    if private_email_screen(document.id):
        document = screen()
    # Never mutate a cached response that another unlocked request may reuse.
    public_panels = [
        panel
        for panel in document.panels
        if panel.type not in {"email", "email_detail"}
        and panel.id != "email"
        and not panel.action_id.startswith(("email:", "email"))
    ]
    return document.model_copy(update={"panels": public_panels})


@app.get("/screen", response_model=Screen)
def get_screen(
    authorization: str = Header(default=""),
    screen_id: str = "home",
    x_dashboard_private: str = Header(default=""),
):
    check(authorization)
    if screen_id not in {
        "home",
        "weather",
        "agenda",
        "email",
        "camera",
        "music",
        "news",
        "html",
        "apps",
    } and not screen_id.startswith(("news:", "event:", "email:", "library:")):
        raise HTTPException(400, "Unknown screen")
    return privacy_document(
        screen(
            None
            if screen_id == "home"
            or (private_email_screen(screen_id) and (x_dashboard_private != "email" or not enabled(configuration(), "important_email")))
            else screen_id
        ),
        x_dashboard_private == "email",
    )


def check(value: str) -> None:
    """Keep token comparison constant-time and credentials out of logs."""
    if not secrets.compare_digest(value.encode(), ("Bearer " + TOKEN).encode()):
        raise HTTPException(401)


@app.get('/screensaver')
def get_screensaver(authorization: str = Header(default='')):
    check(authorization)
    config = configuration() or {}
    settings = ScreensaverConfig.from_content(config)
    if settings is None:
        raise HTTPException(404, 'Screensaver is not configured')
    _, playlist, fallback = settings.files()
    if not playlist and fallback:
        playlist, fallback = [fallback], None
    if not playlist:
        raise HTTPException(404, 'No screensaver videos are available')

    home = privacy_document(screen())
    panels = {panel.id: panel for panel in home.panels if panel.visible}
    selected = [panels[key] for key in dict.fromkeys(settings.widgets) if key in panels]
    if 'weather' in panels and 'weather' in settings.widgets:
        screensaver_weather(panels['weather'], content.get('weather'), config.get('timezone', 'UTC'))
    document = home.model_copy(update={'id': 'screensaver', 'panels': selected})
    prefix = '/media/screensaver/'
    return {
        'idle_seconds': settings.idle_seconds,
        'width_fraction': settings.width_fraction,
        'panel_opacity': settings.panel_opacity,
        'playlist': [prefix + key for key in playlist],
        'fallback': prefix + fallback if fallback and fallback not in playlist else None,
        'document': document,
    }


@app.api_route('/media/screensaver/{key}', methods=['GET', 'HEAD'])
def screensaver_video(key: str, authorization: str = Header(default='')):
    check(authorization)
    settings = ScreensaverConfig.from_content(configuration())
    if settings is not None:
        files, _, _ = settings.files()
        if key in files:
            return FileResponse(files[key], media_type='video/mp4')
    raise HTTPException(404, 'Screensaver video is not available')


@app.get("/artwork/mpd/{key}")
def mpd_artwork(key: str, authorization: str = Header(default="")):
    check(authorization)
    try:
        from .artwork import cached_artwork
    except ImportError:
        from artwork import cached_artwork
    picture = cached_artwork(key)
    if picture is None:
        raise HTTPException(404, "Artwork unavailable")
    from fastapi import Response

    body, mime = picture
    return Response(
        body, media_type=mime, headers={"Cache-Control": "private, max-age=3600"}
    )


@app.post("/actions", response_model=Screen)
def action(
    a: Action,
    authorization: str = Header(default=""),
    x_dashboard_private: str = Header(default=""),
):
    check(authorization)
    reveal = x_dashboard_private == "email" and enabled(configuration(), "important_email")
    if not reveal and (
        private_email_screen(a.action_id) or private_email_screen(a.screen_id)
    ):
        return privacy_document(screen())
    return privacy_document(apply_action(a, authorization), reveal)


def apply_action(a: Action, authorization: str) -> Screen:
    """Dispatch an action, reusing the response for a completed retry."""
    check(authorization)
    if a.request_id in completed:
        return completed[a.request_id]
    if a.action_id.startswith('music:control:'):
        parts = a.action_id.split(':')
        if len(parts) != 4 or parts[2] not in {'mpd', 'spotify'} or parts[3] not in {'previous', 'pause', 'skip'}:
            raise HTTPException(400, 'Unknown player control')
        source, command = parts[2:]
        try:
            content.control(command, source=source)
            select_music_source(configuration() or {}, source)
        except Exception as error:
            try:
                from .playback import PlaybackConflict
            except ImportError:
                from playback import PlaybackConflict
            raise HTTPException(503, str(error) if isinstance(error, PlaybackConflict) else 'Player unavailable; open its music browser and try again')
        return completed.remember(a.request_id, screen('music'))
    if a.action_id in {"music:browse:mpd", "music:browse:spotify"}:
        config = configuration()
        if config is None:
            raise HTTPException(400, "Configure a music source first")
        select_music_source(config, a.action_id.rsplit(":", 1)[1])
        a = a.model_copy(update={"action_id": "music:browse", "screen_id": "music"})
    if (a.action_id.startswith("library:") or
        (a.screen_id.startswith("library:") and a.action_id == "back") or
        (a.action_id == "music:browse" and (configuration() or {}).get("music_source") in {"mpd", "spotify"})
    ):
        try:
            from .music_browse import action_source, handle
        except ImportError:
            from music_browse import action_source, handle
        try:
            config = configuration() or {}
            source = action_source(a, config)
            if not enabled(config, source):
                raise HTTPException(404, "Music provider is disabled")
            result = handle(a, load_theme(), config)
            return completed.remember(a.request_id, result if result is not None else screen("music"))
        except ValueError as error:
            raise HTTPException(400, str(error))
        except OSError as error:
            try:
                from .playback import PlaybackConflict
            except ImportError:
                from playback import PlaybackConflict
            raise HTTPException(503, str(error) if isinstance(error, PlaybackConflict) else 'Music source unavailable; playback could not be completed')
    if a.action_id.startswith("launch:"):
        target = os.environ.get("DASHBOARD_FIRE_ADB", "")
        executable = shutil.which("adb") or str(
            Path.home() / "Android/Sdk/platform-tools/adb"
        )
        package = PACKAGES.get(a.action_id.removeprefix("launch:"))
        if not package:
            raise HTTPException(400, "Unknown app")
        if not target:
            raise HTTPException(
                501, "Fire Stick adapter not configured; no device command sent"
            )
        try:
            result = subprocess.run(
                [
                    executable,
                    "-s",
                    target,
                    "shell",
                    "monkey",
                    "-p",
                    package,
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "-c",
                    "android.intent.category.LEANBACK_LAUNCHER",
                    "1",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode or "Events injected: 1" not in result.stdout:
                raise HTTPException(502, "App launch was not acknowledged")
        except (OSError, subprocess.TimeoutExpired):
            raise HTTPException(502, "Fire Stick unavailable")
        result = screen("apps")
        result.dismiss = True
        return completed.remember(a.request_id, result)
    if a.action_id.startswith("audio:"):
        try:
            from . import audio_controls
        except ImportError:
            import audio_controls
        try:
            audio_controls.control(a.action_id, configuration() or {})
            content.refresh_one("audio", configuration() or {})
        except ValueError as error:
            raise HTTPException(400, str(error))
        except Exception:
            raise HTTPException(503, "Home Assistant audio control unavailable")
        return completed.remember(a.request_id, screen(None if a.screen_id == "home" else "music"))
    if a.action_id.startswith("queue:play:"):
        song_id = a.action_id.removeprefix("queue:play:")
        if not song_id.isdigit() or len(song_id)>12:
            raise HTTPException(400, "Invalid queue entry")
        config = configuration() or {}
        try:
            from .music_sources import play_queue_entry
        except ImportError:
            from music_sources import play_queue_entry
        try:
            play_queue_entry(config, song_id)
            content.refresh_one("mpd", config)
            if config.get('music_source') != 'mpd':
                select_music_source(config, 'mpd')
        except OSError:
            raise HTTPException(503, "Queue entry unavailable; refresh and select again")
        return completed.remember(a.request_id, screen("music"))
    # Live source actions are separate from the preview-only music state below.
    if configuration() is not None:
        config = configuration()
        if a.action_id.startswith("source:"):
            source = a.action_id.split(":", 1)[1]
            if source not in {"spotify", "mpd"}:
                raise HTTPException(400, "Unknown music source")
            select_music_source(config, source)
            result = screen("music")
        elif a.action_id == "music:browse":
            source = config.get("music_source", "spotify")
            url = {
                "mpd": config.get("mpd", {}).get(
                    "browse_url", ""
                ),
                "spotify": "https://open.spotify.com/",
            }[source]
            result = screen("music")
            result.open_url = url
        elif a.action_id in {
            "pause",
            "skip",
            "previous",
            "volume",
            "volume_down",
            "transfer",
        }:
            try:
                content.control(a.action_id)
            except Exception:
                raise HTTPException(503, "Selected music source is unavailable")
            result = screen(None if a.screen_id == "home" else "music")
        elif a.action_id.startswith("news:"):
            key = a.action_id.split(":", 1)[1]
            item = next(
                (
                    row
                    for row in content.get("news")["data"].get("items", [])
                    if row.get("key") == key
                ),
                None,
            )
            if item is None:
                raise HTTPException(404, "Story no longer available")
            result = screen("news")
            result.open_url = item.get("url", "")
        elif a.action_id.startswith(("event:", "email:")):
            return screen(a.action_id)
        elif a.action_id == "back" and a.screen_id.startswith(
            ("news:", "event:", "email:")
        ):
            return screen(
                "news"
                if a.screen_id.startswith("news:")
                else "email" if a.screen_id.startswith("email:") else "agenda"
            )
        else:
            result = None
        if result is not None:
            if result.open_url:
                parsed = urlparse(result.open_url)
                if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                    raise HTTPException(400, "Invalid browser URL")
            return completed.remember(a.request_id, result)
    # In preview mode, keep the existing deterministic sample controls.
    if a.action_id not in {p.id for p in screen().panels} | {
        "back",
        "pause",
        "skip",
        "volume",
    }:
        raise HTTPException(400, "Unknown action")
    if a.action_id == "pause":
        music_state["paused"] = not music_state["paused"]
    if a.action_id == "skip":
        music_state["track"] += 1
    if a.action_id == "volume":
        music_state["volume"] = min(100, music_state["volume"] + 5)
    if a.action_id in {"pause", "skip", "volume"}:
        result = screen(None if a.screen_id == "home" else "music")
    else:
        result = screen(
            None
            if a.action_id == "back"
            else (
                a.action_id
                if a.action_id in {p.id for p in screen().panels}
                else "music"
            )
        )
    return completed.remember(a.request_id, result)


@app.post("/activate")
async def activate(authorization: str = Header(default="")):
    check(authorization)
    for ws in tuple(clients):
        try:
            await asyncio.wait_for(
                ws.send_json(
                    DashboardEvent(
                        type="activate", screen=privacy_document(screen())
                    ).to_message()
                ),
                timeout=3,
            )
        except Exception:
            clients.discard(ws)
    return ConnectedClients(connected=len(clients))


@app.post("/update")
async def update(document: Screen, authorization: str = Header(default="")):
    check(authorization)
    for ws in tuple(clients):
        try:
            await asyncio.wait_for(
                ws.send_json(
                    DashboardEvent(
                        type="update", screen=privacy_document(document)
                    ).to_message()
                ),
                timeout=3,
            )
        except Exception:
            clients.discard(ws)
    return ConnectedClients(connected=len(clients))


@app.websocket("/events")
async def events(ws: WebSocket):
    """Keep authenticated overlay connections until the client disconnects."""
    if not secrets.compare_digest(
        ws.headers.get("authorization", ""), "Bearer " + TOKEN
    ):
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)

try:
    from .chat import router as chat_router
except ImportError:
    from chat import router as chat_router
app.include_router(chat_router)


@app.get("/widgets")
def widget_patch(
    groups: str,
    screen_id: str = "home",
    authorization: str = Header(default=""),
    x_dashboard_private: str = Header(default=""),
    screensaver_email: bool = False,
):
    """Return only requested widget snapshots, never a navigation side effect."""
    check(authorization)
    selected = set(groups.split(','))
    sensor_fields = {
        'sensor_readings': ('sensor_readings',),
        'sensor_history': ('sensor_history', 'sensor_history_status'),
    }
    allowed = {'music','environment','emails','calendar','weather','news','clock','library'} | sensor_fields.keys()
    if not selected or not selected <= allowed:
        raise HTTPException(400, "Unknown widget group")
    document = get_screen(authorization=authorization, screen_id=screen_id, x_dashboard_private=x_dashboard_private)
    patches = []
    for panel in document.panels:
        id = panel.id
        group = ('library' if id == 'library' else 'music' if id == 'music' or id.startswith('music.') else
                 'weather' if id == 'weather' or id.startswith('weather.') else
                 'emails' if id == 'email' or id.startswith('selected.email.') else
                 'calendar' if id == 'agenda' or id.startswith('agenda.') else
                 'news' if id == 'news' or id.startswith('news.') else None)
        if id == 'selected.article':
            group = 'calendar' if screen_id.startswith('event:') else 'news'
        if group in selected:
            patch = panel.model_dump()
            if screensaver_email and id == 'email' and x_dashboard_private == 'email' and enabled(configuration(), 'important_email'):
                recent = recent_email_keys(content.get('emails')['data'].get('items', []))
                data = patch['data']
                items = [item for item in data.get('items', []) if item.get('key') in recent]
                data.update(items=items, count=str(len(items)))
                if not items and data.get('status') == 'ready':
                    data['empty'] = 'No actionable email from the past week'
            patches.append(patch)
    data_updates = {}
    sensor_keys = [key for group in selected & sensor_fields.keys() for key in sensor_fields[group]]
    if sensor_keys:
        for panel in document.panels:
            if panel.id == 'sensors':
                data_updates['sensors'] = {key: panel.data[key] for key in sensor_keys if key in panel.data}
    if 'environment' in selected and 'weather' not in selected:
        for panel in document.panels:
            if panel.id == 'weather':
                data_updates['weather'] = {key:panel.data[key] for key in ('environment','environment_status') if key in panel.data}
    if 'music' in selected and screen_id.startswith('library:') and 'library' not in selected:
        for panel in document.panels:
            if panel.id == 'library':
                data_updates['library'] = {key: panel.data[key] for key in ('now_playing','buttons','message')}
    config = configuration()
    retry = []
    if config is not None:
        library_source = None
        if screen_id.startswith('library:'):
            try:
                from .music_browse import decode
            except ImportError:
                from music_browse import decode
            library_source = decode(screen_id).source
        providers = {'music':[library_source] if library_source else ['mpd', 'spotify'], 'environment':['environment'], 'emails':['emails'], 'calendar':['calendars'], 'weather':['weather','weather_history','weather_rain_history','weather_observations','weather_gusts'], 'news':['news']}
        if 'sensors' in data_updates:
            providers.update({group: [group] for group in sensor_fields})
        retry = [group for group in selected if any(content.get(name)['state']=='loading' for name in providers.get(group,[]))]
    return {'screen_id':document.id,'panels':patches,'data_updates':data_updates,
            'header': {'clock':document.clock,'subtitle':document.subtitle,'badge':document.badge} if 'clock' in selected else {}, 'retry':retry}


@app.get("/artwork/library/{album_id}")
def library_artwork(album_id: str, authorization: str = Header(default="")):
    check(authorization)
    if not enabled(configuration(), "mpd"):
        raise HTTPException(404, "MPD is disabled")
    try:
        from .music_library import catalog
    except ImportError:
        from music_library import catalog
    from fastapi.responses import Response
    try:
        payload = catalog().thumbnail(album_id, configuration() or {})
        return Response(payload, media_type="image/jpeg", headers={"Cache-Control":"private, max-age=3600"})
    except (ValueError, OSError):
        raise HTTPException(404, "Artwork unavailable")


@app.get("/music/library/status")
def library_status(authorization: str = Header(default="")):
    check(authorization)
    if not enabled(configuration(), "mpd"):
        raise HTTPException(404, "MPD is disabled")
    try:
        from .music_library import catalog
    except ImportError:
        from music_library import catalog
    return catalog().summary()
