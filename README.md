# TV Dashboard & Ad Blocking (i.e. Netflix)

TV Dashboard is a self-hosted replacement dashboard for **Fire TV and Android TV**
with optional **ad blocking** and a **home automation interface**. Use the TV
remote to launch apps, check weather and calendars, browse news, control music,
and run configured Home Assistant actions, such as switching an amplifier or
starting a movie scene.

> **AI development disclosure**
> This project was developed with the help of AI coding agents.

## System overview

![Wiring diagram showing the Fire TV Dashboard app and Python backend, HDMI splitter, USB capture into the Raspberry Pi, HyperHDR and Ambilight, and the ad overlay on Google TV](docs/diagrams/tv-dashboard-wiring.png)

[Open the full-size vector diagram](docs/diagrams/tv-dashboard-wiring.svg).

The diagram shows both systems in one installation. They run independently.
For the [dashboard](#dashboard), install the TV app and run the Python backend
on a host the TV app can reach. For [ad blocking](#ad-blocking), start with an
HDMI source, a capture host and a compatible TV running the overlay receiver.
You can set up either system on its own.

## Dashboard

The dashboard has two parts. A self-hosted Python server (FastAPI) gathers
content from configured feeds and integrations, or uses sample data for the
demo. It builds a versioned JSON screen with the widget types, their content
and actions, and the screen's layout and theme. The Android TV or Fire TV app
renders those widgets with Jetpack Compose.

The TV fetches screens over authenticated HTTP on port 8766 and can refresh
individual widgets as their data changes. A WebSocket carries backend update
and overlay events. When you select a story or trigger a music or home
automation control, the app sends an action ID to the server. The server can
run the action, send back an updated screen or detail view, or tell the app to
open a link in the browser. App shortcuts launch installed TV apps locally.

Use the remote's directional buttons to move between panels, OK to open a
detail view, and Back to return.

![Fire TV dashboard with app shortcuts, weather, news and home automation controls](docs/screenshots/fire-tv-dashboard.webp)

*The dashboard running on Fire TV. Private fields are masked.*

![Fire TV dashboard screensaver with an animated kaleidoscope background and a compact information rail](docs/screenshots/fire-tv-screensaver.webp)

*The dashboard’s video screensaver with private fields masked. Background by
[Colors Motion Graphics](https://www.pexels.com/video/pulsating-purple-and-blue-neon-kaleidoscope-36029108/).*

### Android TV widgets

Each panel has a `type` that selects a renderer and a `data` object for
widget-specific fields. Panels also share fields for titles, layout, actions,
and media URLs. Some widgets appear in detail views or need an optional
integration.

| Widget | What it does | Content it accepts |
| --- | --- | --- |
| Weather (`weather`) | Shows current conditions and forecasts. The compact view can also display indoor readings. | Current temperature, units, condition and icon, hourly temperatures and precipitation, daily highs and lows, and optional temperature, humidity and AQI readings. The live setup uses Open-Meteo and can add Home Assistant readings. |
| Calendar (`agenda`) | Shows upcoming events or a week at a glance. | Event rows with a day, time, title and optional subtitle. The backend can populate these from configured calendar feeds. |
| News (`news`) | Rotates through headlines in the overview and opens a story list. | A single headline and source or a list of briefings with titles, sources and optional thumbnails. The backend can populate them from RSS feeds. |
| Email summary (`email`) | Shows a count and a list of messages that need attention. The live inbox is revealed with the remote. | Summary rows with a subject or title, a subtitle such as sender or next step, and optional glyphs. The optional email integration reads a validated local JSON file. |
| Email detail (`email_detail`) | Opens a scrollable view for a selected message. | Labeled fields such as sender, subject, summary and suggested next step. |
| List (`list`) | Provides selectable rows for news, calendar, email or custom content. | Row titles, subtitles, optional thumbnails, an action ID per selectable row and an optional empty-state message. |
| Article (`article`) | Renders a story or event detail with optional artwork. | A title, plain-text body and optional `image_url`. |
| Now playing (`music`) | Shows the active track, playback progress and available controls. | Track title, artist, source and timing, plus optional artwork, upcoming tracks and playback or source-selection actions. |
| Source player (`music_player`) | Shows a dedicated MPD or Spotify player in the music detail view. | Source and playback state, title, artist and album, artwork, elapsed time and controls such as play/pause and browse. |
| Music queue (`music_queue`) | Shows a scrollable queue, highlights the current track and lets you select tracks with assigned actions. | Ordered track rows with title, subtitle, duration, current-track flag and optional action IDs. |
| Music library (`music_library`) | Opens a full-screen browser for a configured MPD or Spotify library. | Pages of artist, album, playlist or track entries, artwork URLs, navigation and playback actions, and a search query. |
| Home Assistant sensor trends (`sensor_trends`) | Shows live readings alongside auto-scaling graphs of the last three hours. | Optional temperature, power and AQI entities. Current values poll every five seconds and recorded history refreshes every five minutes. |
| Audio and home controls (`audio_controls`) | Displays room volume and sends actions such as changing volume, switching an amplifier or starting a Home Assistant scene. | Volume and status, plus rows of buttons with labels or glyphs, action IDs, and enabled or selected states. |
| App shortcuts (`apps`) | Displays a dock and opens installed TV apps with the remote. | Button labels and action IDs, Android package mappings for installed app icons, and optional fallback glyphs and colors. |
| Camera (`camera`) | Displays a preview image and plays the configured feed in the detail view. | An optional `image_url`, a compatible `stream_url` the TV can reach, and optional captions or status labels. |
| Facts (`facts`) | Lays out labeled values, such as wind, humidity or sunset time. | `data.items` with a label and value for each reading. |
| Chart (`chart`) | Plots a line for forecast or historical readings. | Labeled numeric points, optional timestamps, a summary and an optional source or status. |
| Text (`text`) | Displays a plain title and body. | The panel's `title` and `body` fields. |
| HTML (`html`) | Shows a text summary and displays static HTML in its detail view. | Inline HTML in the panel's `html` field. The WebView disables JavaScript and network loads. |

The overview can also show an **OpenClaw chat** panel. It takes typed or dictated
text and displays the conversation returned by the Python server's chat endpoint.
The optional **video screensaver** takes a playlist of compatible MP4 files
and reuses dashboard content such as weather, calendar, news and now playing.

See the [screen JSON example](examples/screen.json) and
[Python authoring example](backend/examples.py) for custom widgets and layouts.
The [module guide](docs/modules/index.md) covers the live content sources.

### Run the demo

#### 1. Start the Python backend

On the machine that will host the backend, run these commands from the
repository root. The example uses Python 3.11 or newer and a Unix shell.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m backend.run
```

The backend listens on port **8766**. It generates a connection token in
`.runtime/token` on first start. Keep that file private. Use plain HTTP only
on a trusted local network.

#### 2. Build and install the TV app

Install JDK 17, Android SDK Platform 35, Build Tools 35.0.0, and Platform Tools.
Set `ANDROID_HOME` to the SDK directory or configure the SDK in Android Studio.
Use the included Gradle wrapper to build the APK:

```sh
cd android
./gradlew assembleDebug
```

With ADB debugging enabled and your TV authorized, install the APK. Run
`adb devices` to confirm that the intended device is connected.

```sh
adb install app/build/outputs/apk/debug/app-debug.apk
```

#### 3. Connect the app to the backend

1. Open **TV Dashboard** on the TV.
2. Enter the backend URL as reachable from the TV, for example
   `http://your-backend-host:8766`, and the token from `.runtime/token`.
3. Grant the Android overlay permission if you want the dashboard to display
   over another input or app and the device supports that permission.

The Menu button opens the connection screen on supported remotes.

### Add live content

- Use `.runtime/content.json` for weather, RSS, calendar, and screensaver
  settings. The backend reads this file at runtime. Keep private calendar
  subscription URLs and other credentials out of Git.
- To choose a weather location, run
  `.venv/bin/python tools/configure_content.py weather 'Your city'`.
  The command lists matches. Add `--result 1` to select the first result.
- For the video screensaver, provide your own compatible media files and
  configure the media directory and playlist.
- Home Assistant, MPD, Spotify, and OpenClaw integrations require their own
  services and configuration. See the adapter code in `backend/` before
  enabling them. The demo works without these integrations.
See the [dashboard module guide](docs/modules/index.md) and the
[OpenClaw email prompt and setup](docs/modules/email.md).

### Customize screens

Edit `backend/theme.json` to adjust colors and panel styling. Set
`DASHBOARD_SCREEN_FILE` to a screen JSON file to supply a custom layout.
The [example screen](examples/screen.json) shows the
shape of a screen document. HTML panels display static content.

![A custom HTML panel displaying sample text inside the TV app](docs/screenshots/custom-panel-demo.png)

*Custom HTML panel with sample text.*

## Ad blocking

### Video and control flows

1. **Fire TV → splitter → Google TV via HDMI.** The splitter sends the
   streaming player's picture and audio to the TV's HDMI input and a second
   HDMI output to the capture dongle. On a compatible splitter that second
   output can be downscaled for capture.
2. **Capture dongle → Raspberry Pi via USB.** HyperHDR opens the USB video
   device and exposes preview frames. The capture comes from the splitter
   upstream of the TV overlay, so the detector keeps seeing the original
   ad markers while the overlay is visible.
3. **HyperHDR → Python detector over loopback.** On the same Pi, the detector
   reads frames from HyperHDR's authenticated WebSocket, typically on port
   8090. It checks calibrated regions for cues such as a narrow yellow marker
   or a high-contrast **Ad** label. At up to four samples per second, three
   consecutive matches confirm an ad and two misses clear it. An optional
   foreground-app check limits detection to configured players.
4. **Python detector → TV overlay receiver over the network.** The detector
   sends authenticated HTTP show, renew and clear messages directly to the
   receiver on Google TV, by default on TCP port 5002. The receiver draws a
   full-screen cover or side panel and mutes TV media audio while the ad
   continues playing. It removes the overlay and restores the audio it muted
   on clear or after three seconds without a renewal.
5. **RSS → Python detector → overlay text.** An optional background worker
   on the Pi fetches and caches configured feeds, such as the BBC World and
   Guardian feeds pictured above. The detector includes selected stories in
   its overlay messages. The receiver renders the text it is sent.
6. **HyperHDR → Ambilight LEDs.** In the pictured setup, HyperHDR uses the
   same video feed to drive the strip behind the TV over GPIO/PWM.
   The LED strip is optional for ad blocking.

Keep HyperHDR and the detector on the same capture host for loopback access.
The Pi needs a trusted LAN or isolated TV segment that reaches the overlay
receiver. Enable outbound web access from the Pi if you configure RSS. The
dashboard app uses its own connection to the backend.

### Hardware used in this setup

| Part | Role | Price paid |
| --- | --- | ---: |
| [Sewell SW-33063 EchoSplit 1×2 HDMI splitter with downscaling](https://sewelldirect.com/products/echosplit-1x2-hdmi-splitter-with-downscaling) | Sends HDMI to the TV and a downscaled feed to the capture dongle | $11 |
| Generic video capture card listed as **4K USB 3.0 HDMI to USB-C, 1080p60 HDMI Capture Card** | Sends the HDMI capture branch to the Raspberry Pi over USB | $16 |
| Raspberry Pi already running [HyperHDR](https://github.com/awawa-dev/HyperHDR) for Ambilight | Supplies the local capture feed and runs the detector | Already on hand |

The prices are what I paid for the splitter and dongle. See the
[ad-blocking setup guide](docs/modules/ad-blocking.md) for wiring, network
topology, configuration, and detector calibration.

## Development

| Directory | Contents |
| --- | --- |
| `android/` | Native Android TV app and independently buildable overlay receiver |
| `backend/` | Python API, screen definitions, and provider adapters |
| `ad_overlay/` | Separate HDMI-capture ad controller |
| `tools/` | Configuration and development helpers |
| `examples/` | Disabled-by-default configurations, demo email output, and service templates |
| `docs/` | Module setup guides, diagrams and demo screenshots |

Run the Android unit tests with `cd android && ./gradlew :app:testDebugUnitTest :overlay:testDebugUnitTest`.
For the Python tests, install `pytest` and `httpx` into the same virtual
environment, then run `.venv/bin/python -m pytest backend`.

## License

Project-authored source is released under the [MIT License](LICENSE). Third-party dependencies retain their own licenses.
