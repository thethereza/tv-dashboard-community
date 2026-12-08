# Optional dashboard modules

The dashboard displays demo data without a live configuration. To configure an
installation, run `umask 077`, copy [the example configuration](../../examples/dashboard.json)
to `.runtime/content.json`, and enable only the sections you need. Sections use
an explicit boolean `enabled`. Relative paths are resolved from the backend
working directory. Keep runtime files, keys, calendar URLs and media outside Git.

| Module | What it needs | How to check it |
| --- | --- | --- |
| Weather | `weather` with a location and units. The location helper saves the result privately. | Open Weather and compare the label and units. |
| News | `news.feeds` entries with `name` and HTTP(S) `url`. | Open News and compare its headlines to the configured feed. |
| Camera | Optional `DASHBOARD_CAMERA_URL` with a stream the TV can reach. | Open the Camera detail and verify playback and Back on the target TV. |
| Calendars | `calendars.feeds` entries with `name` and HTTPS or webcal `url`. The calendar helper reads the URL without echoing it. | Start with a test calendar and check event times. |
| Screensaver | `screensaver` with an absolute directory, MP4 playlist, and optional idle interval. | Open the screensaver on the TV and verify playback and return to the dashboard. |
| Home Assistant | `home_assistant.url`, readable `token_file`, and an `entities` mapping for the sensors you use. Set `amplifier_entity` or `movie_scene` only if you want those actions. | Check a read-only sensor before enabling audio actions. |
| NOAA observations | `noaa_observations.station` with a station that supplies wind data. It complements forecast data in Weather. | Check the wind observation timestamps and station. |
| MPD | `mpd.host`, port, and optional local music directory. Set `music_source` to `mpd` to prefer it. | Use Browse MPD, then test playback on a disposable queue. |
| Spotify | `spotify.device_name` and access to the local MPRIS session for playback. For account browsing, supply your own Spotify application credentials using the authorization helper. | Check device selection before trying transfer or playback. |
| Shared volume | `audio_output.sink` and a working PulseAudio/PipeWire session for the backend user. | Run `pactl get-sink-volume @DEFAULT_SINK@` as that user. |
| OpenClaw chat | `openclaw_chat.executable` on a host where the backend user can access the gateway. | Use a dedicated TV conversation and send a test question. |
| Email | Public example prompt, validated local JSON publisher, and a TV reveal control. | Start with synthetic data. [Email setup](email.md) |

With both music integrations enabled, the backend can coordinate playback between
them. Enable shared volume separately. Keep the dashboards and third-party
services behind a trusted network boundary. Use the [systemd examples](../../examples/systemd)
for separate, unprivileged services if you need automatic Linux startup.

The HDMI ad blocker can run on its own. See the [ad-blocking setup guide](ad-blocking.md).

## Home Assistant sensor trends

Enable `home_assistant`, set its URL and token file, and add a `trend_entities`
object inside that section of `.runtime/content.json`. Replace these sample
entity IDs with your own. You can configure any of the three rows.

```json
"trend_entities": {
  "temperature": "sensor.example_outdoor_temperature",
  "power": "sensor.example_power",
  "aqi": "sensor.example_aqi"
}
```

Open the dashboard Home screen to see this widget beside the app shortcuts.
Readings refresh every five seconds. Home Assistant Recorder must track the
entities for the three-hour charts, which refresh every five minutes. The
existing `entities` mapping configures the weather panel independently.
