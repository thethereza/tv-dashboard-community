# TV Dashboard

TV Dashboard is a self-hosted replacement dashboard for **Fire TV and Android TV**
with optional **ad blocking** and a **home automation interface**. Use the TV
remote to launch apps, check weather and calendars, browse news, control music,
and run configured Home Assistant actions, such as switching an amplifier or
starting a movie scene.

![Fire TV dashboard with app shortcuts, weather, news and home automation controls](docs/screenshots/fire-tv-dashboard.webp)

*The dashboard running on Fire TV. Private fields are masked.*

![Fire TV dashboard screensaver with an animated kaleidoscope background and a compact information rail](docs/screenshots/fire-tv-screensaver.webp)

*The dashboard’s video screensaver with private fields masked. Background by
[Colors Motion Graphics](https://www.pexels.com/video/pulsating-purple-and-blue-neon-kaleidoscope-36029108/).*

## How it works

```mermaid
flowchart LR
    Sources["Sample data or configured sources"] --> Backend["Python backend"]
    Backend <-->|"Authenticated requests and screen updates"| TV["Android TV or Fire TV"]
```

The backend serves sample screens until you configure live content. This lets
you get the app connected before adding accounts, feeds, or other services.
Use the remote's directional buttons to move between panels, OK to open a
detail view, and Back to return. The TV app launches installed apps locally.

## How ad blocking works

An HDMI splitter sends the same Fire TV output to the display and to a USB
capture dongle connected to a Raspberry Pi. On the Pi, HyperHDR supplies
preview frames to the Python detector over a local WebSocket. The detector
looks for calibrated visual cues, such as a narrow yellow marker or a
high-contrast **Ad** label, where the streaming player shows its ad badge.
At up to four frames per second, it takes three consecutive matches to
confirm an ad and two misses to clear it.

During a confirmed ad, the detector sends short, authenticated renewals to the
Android TV overlay receiver. The receiver covers part or all of the picture and
mutes audio while the ad plays. It clears the overlay and restores audio when
the ad ends, or within three seconds of the last renewal if contact is lost.
The player continues to run underneath,
so playback resumes at the end of the break. Optional foreground-app checks
limit detection to supported players. The capture branch is upstream of the
overlay, which lets the detector keep seeing the original badge while the
overlay is visible.

### Hardware used in this setup

| Part | Role | Price paid |
| --- | --- | ---: |
| [Sewell SW-33063 EchoSplit 1×2 HDMI splitter with downscaling](https://sewelldirect.com/products/echosplit-1x2-hdmi-splitter-with-downscaling) | Sends HDMI to the TV and a downscaled feed to the capture dongle | $11 |
| Generic video capture card listed as **4K USB 3.0 HDMI to USB-C, 1080p60 HDMI Capture Card** | Sends the HDMI capture branch to the Raspberry Pi over USB | $16 |
| Raspberry Pi already running [HyperHDR](https://github.com/awawa-dev/HyperHDR) for Ambilight | Supplies the local capture feed and runs the detector | Already on hand |

The prices are what I paid for the splitter and dongle. See the
[ad-blocking setup guide](docs/modules/ad-blocking.md) for wiring, network
topology, configuration, and detector calibration.

## Run the demo

### 1. Start the Python backend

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

### 2. Build and install the TV app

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

### 3. Connect the app to the backend

1. Open **TV Dashboard** on the TV.
2. Enter the backend URL as reachable from the TV, for example
   `http://your-backend-host:8766`, and the token from `.runtime/token`.
3. Grant the Android overlay permission if you want the dashboard to display
   over another input or app and the device supports that permission.

The Menu button opens the connection screen on supported remotes.

## Add live content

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
- The separate controller in `ad_overlay/` requires a compatible capture setup
  and an overlay receiver. The Android app in `android/` works without it.

See the [module guide](docs/modules/index.md), [OpenClaw email prompt and setup](docs/modules/email.md),
and [ad detection, HyperHDR and TV receiver setup](docs/modules/ad-blocking.md).

## Customize screens

Edit `backend/theme.json` to adjust colors and panel styling. Set
`DASHBOARD_SCREEN_FILE` to a screen JSON file to supply a custom layout.
The [example screen](examples/screen.json) shows the
shape of a screen document. HTML panels display static content.

![A custom HTML panel displaying sample text inside the TV app](docs/screenshots/custom-panel-demo.png)

*Custom HTML panel with sample text.*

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
