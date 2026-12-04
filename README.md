# TV Dashboard

TV Dashboard is a self-hosted replacement dashboard for **Fire TV and Android TV**
with optional **ad blocking** and a **home automation interface**. Use the TV
remote to launch apps, check weather and calendars, browse news, control music,
and run configured Home Assistant actions, such as switching an amplifier or
starting a movie scene.

## System overview

![Wiring diagram showing the Fire TV Dashboard app and Python backend, HDMI splitter, USB capture into the Raspberry Pi, HyperHDR and Ambilight, and the ad overlay on Google TV](docs/diagrams/tv-dashboard-wiring.png)

[Open the full-size vector diagram](docs/diagrams/tv-dashboard-wiring.svg).

The diagram shows both systems in one installation. They run independently.
For the [dashboard](#dashboard), install the TV app and run the Python backend
on a host the TV app can reach. For [ad blocking](#ad-blocking), start with an
HDMI source, a capture host and a compatible TV running the overlay receiver.
You can set up either system on its own.

## Dashboard

The native app on the Fire TV Stick opens an authenticated connection to the
Python backend on port 8766. It makes HTTP requests for screens and remote
actions and receives screen updates over a WebSocket. The backend starts with
demo data. When configured, it fetches weather, calendars, news and email,
controls music, and sends actions to Home Assistant. The TV app launches
installed streaming apps directly on the stick.

Use the remote's directional buttons to move between panels, OK to open a
detail view, and Back to return.

![Fire TV dashboard with app shortcuts, weather, news and home automation controls](docs/screenshots/fire-tv-dashboard.webp)

*The dashboard running on Fire TV. Private fields are masked.*

![Fire TV dashboard screensaver with an animated kaleidoscope background and a compact information rail](docs/screenshots/fire-tv-screensaver.webp)

*The dashboard’s video screensaver with private fields masked. Background by
[Colors Motion Graphics](https://www.pexels.com/video/pulsating-purple-and-blue-neon-kaleidoscope-36029108/).*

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
