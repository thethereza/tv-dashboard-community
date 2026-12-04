# HDMI ad detection and overlay

The ad blocker detects calibrated on-screen cues on an HDMI capture feed,
then asks a separate Android TV receiver to show an expiring overlay and mute
the media stream during the break. It does not skip playback. It runs without
the dashboard API. The [standalone receiver source](../../android/overlay)
and [Python detector source](../../ad_overlay) build and run separately.

```mermaid
flowchart LR
    Player["HDMI player"] --> Split["HDMI splitter"]
    Split -->|"HDMI picture and audio"| TV["Android or Google TV"]
    Split -->|"HDMI capture branch"| USB["USB capture"]
    USB --> HDR["HyperHDR on Linux capture host"]
    HDR -->|"Local authenticated image stream"| Detector["Python detector"]
    Detector -->|"Bearer renew or clear to TCP 5002"| Receiver["Receiver app on TV"]
    Receiver -->|"Fullscreen or side panel and owned mute"| TV
    Detector -.->|"Optional authorized foreground check"| Player
```

The capture branch must be upstream of the overlay, so the detector always
sees the original picture. Use hardware and sources you are authorized to
capture. Input formats and protected sources may prevent capture. This setup
assumes a usable HyperHDR preview and a TV that grants overlay permission.

## Network and installation

| Flow | Recommended placement |
| --- | --- |
| Detector to HyperHDR | Same Linux host and loopback WebSocket, normally TCP 8090 |
| Capture host to receiver | Isolated TV segment or trusted LAN, TCP 5002 by default |
| Controller diagnostics | Capture host loopback only, TCP 8767 |
| ADB foreground check | Optional. Capture host to an authorized player over the trusted network |
| RSS | Optional outbound HTTP(S) from the capture host |

Do not forward the receiver, diagnostics, HyperHDR or ADB ports to the internet.
The receiver uses a bearer token over HTTP on the trusted segment. Keep other
clients off that segment if they could observe traffic. Use a separate receiver
token and HyperHDR token.

1. Configure USB capture in HyperHDR and verify its video preview. Save an
   authorized HyperHDR session token in a file readable only by the controller.
2. Build the independent receiver using
   `cd android && ./gradlew :overlay:assembleDebug`. Install
   `overlay/build/outputs/apk/debug/overlay-debug.apk` on the receiver TV with
   authorized ADB. Open **TV Dashboard Overlay Receiver**, grant overlay
   permission, set a shared token and port, and choose **Save and start**.
   Start the receiver from its settings screen after a reboot.
3. In the repository root on the capture host, install the Python requirements
   from `ad_overlay/requirements.txt` into a venv. Copy
   [the controller example](../../examples/ad-controller.json) to a private
   file. Enter the reachable receiver URL and the paths to both token files.
   Use a random token of at least 24 characters. The receiver uses the same
   token as the controller's receiver token file.
4. Run `.venv/bin/python -m ad_overlay.controller --config .runtime/ad-controller.json`.
   Check `curl http://127.0.0.1:8767/status` on that host. Use the
   [service example](../../examples/systemd/tv-ad-controller.service) for a
   persistent installation after the foreground run works.

To enable the foreground gate, add an `app_gate` object to the controller
configuration. Supply `serial` from your own `adb devices` output, `packages`
as a list of allowed application package names, and optionally the local
`adb` executable path. An absent or null `app_gate` leaves the detector ungated.
Require a confirmed foreground app for sources where another Ad label
could match the calibrated cue.

## Calibration and leases

The example profile expects a **1280 × 360** HyperHDR preview. Calibrate the
size and cue coordinates for your source in a local copy of the profile.
Inspect a sample without an ad and a sample with each advertised cue.

- A narrow yellow marker with a dark edge triggers fullscreen.
- A high-contrast `Ad` glyph in a calibrated position triggers the side panel.
  The search checks a narrow neighborhood and the configured alternate positions.
- Three matching samples assert an ad and two misses clear it. The detector
  samples at up to four frames per second. An unknown or stale signal releases
  the overlay. Optional foreground gating blocks ads when the target app
  cannot be confirmed.
- When active, the controller renews about once a second. The TV's lease expires
  locally after three seconds without a renewal. Clear, screen-off and stopping
  the service remove the overlay and restore audio when owned. If the receiver
  process is force-stopped mid-mute, start it again to attempt audio recovery. Turning off the
  controller or disconnecting the network is a practical failure-path test.

![Synthetic timing chart for capture, detection, overlay renewal and expiry](../diagrams/ad-timing.svg)

For a controlled test with the TV free, POST
`http://127.0.0.1:8767/test?duration=3` from the capture host. Use
`duration=0` to cancel. The receiver requires a valid bearer token and limits
notification size and lease duration. Without RSS, it shows a simple waiting
message. With RSS, it rotates cached headlines separately from frame capture.

![Illustration of the standalone receiver's side panel beside a synthetic TV image](../diagrams/receiver-panel.svg)

*Receiver layout illustration. Actual display and audio behavior depend on the TV.*
