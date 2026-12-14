# Formula 1 / v0.10.0

Formula 1 is a native sport, not an external plugin. It uses original, compact 64×32 screens and the existing ULS priority and fair-rotation rules. Existing installations migrate with F1 disabled. The package version remains the latest stable release until the candidate passes physical validation.

## Setup and on-board testing

1. In **Sports**, select **Formula 1**, enable it and save. Enable calendar countdown, circuit, championship standings and latest results as desired. F1 is also available as an optional automatic sport news source.
2. Practice, qualifying (including sprint qualifying), sprint and race sessions are individually selectable. Session times use the board's local timezone; countdowns use UTC internally.
3. The F1 display rotation controls the total time for each appearance; leaderboards paginate through every driver or constructor, four rows at a time. Increase rotation seconds if the pages go by too fast. Enter comma-separated driver acronyms or team names to highlight favorites; this does not remove other drivers from a leaderboard.
4. Turn on **Simulated race** and save to exercise the live timing layout, leader change, safety car/red flag, finish and return to idle on the preview or physical matrix. It repeats every three minutes, is marked DEMO and makes no provider requests. With **Animated circuit map** enabled, it also displays the Miami circuit and five synthetic moving cars. The cars slow during the safety-car period and stop during the red flag. Disable simulation afterward. It is synthetic, not historical footage or recorded telemetry.
5. Normal F1 live sessions share the existing live-sports rotation (idle news, standings and plugins are suppressed). Optional exclusive F1 live priority keeps the display on racing until the race/session finishes or data becomes stale. Ordinary scoring alerts retain their existing priority.
6. The **Animated circuit map** setting (enabled by default for the opt-in F1 sport) adds a separate live rotation slot only when positions are available. The leaderboard retains its full configured slot duration. Colored dots identify teams; a white cross marks the leader and a yellow cross marks a favorite. The footer identifies P1 and counts visible tracked cars. Disable the map if you prefer timing only. The F1 dashboard reports its map status.

## Providers

- [Jolpica F1](https://github.com/jolpica/jolpica-f1): calendar, UTC session times, driver/constructor standings and latest race classification; no credentials configured in ULS. Cached refresh defaults to 15 minutes.
- [OpenF1 documentation](https://openf1.org/): optional authenticated live data: confirmed session status, positions/intervals, completed laps, tire compounds, race-control flags and approximate car locations. Live access requires an account with the appropriate subscription/permissions. Historical OpenF1 information is available under the provider's rules. ULS does not bundle or buy access.
- **ESPN (experimental, opt-in):** keyless session classification fallback when OpenF1 is unavailable or returns no confirmed session. ESPN exposes individual session statuses and ordered competitor records; ULS does not assume access to gaps, tire compounds, race-control messages, or live car locations. This is an unofficial, undocumented endpoint, not a guaranteed supported API. Review applicable provider terms before enabling it.
- [Circuit outlines](F1-CIRCUITS-LICENSE.md): small offline geometry dataset under the MIT license. Closest circuit is matched by schedule coordinates; unknown or unavailable outlines fall back to text. These geographic outlines are for pre-session screens and synthetic simulation only; live positions are never overlaid on them.
- Motorsport.com publishes an F1 RSS feed for headlines. RSS, including its source attribution, follows the existing ULS news rules.

Feeds and geometry are cached. Provider errors retain previously fetched calendar/standings/results. A failed live feed cannot hold live priority indefinitely: live snapshots expire after 90 seconds (relative to the selected delay). Missing live access never fabricates a live leaderboard from scheduled times. Optional spoiler delay buffers the displayed snapshots, including flags and session finals, for 0–120 seconds.

### Configure the free ESPN fallback (experimental)

In **Sports → Configure Sport → Formula 1**, enable **Experimental free ESPN classification fallback** and save. This is disabled by default for both new and existing installations until actual live behavior is verified. It does not require an OpenF1 account, a separate API key, or a paid subscription. A valid OpenF1 page always takes precedence, including its final and map.

The worker polls only during the configured eligible session window, every 15 seconds (60 seconds after network errors). It matches session type and scheduled UTC time and requires explicit in-progress status and unique ordered driver records before entering live priority. It does not infer a live race from calendar times or the overall weekend status. The matrix identifies the source as **ESPN F1 LIVE** or **ESPN F1 FINAL**. Driver names may be shortened to fit the display; no gaps, tire compounds, team colors, flags or moving positions are manufactured. The existing delay, live rotation, and stale-snapshot expiry apply. The dashboard reports the timing source and why a live map is unavailable. Opting out immediately suppresses previously buffered ESPN pages.

Observed provider responses for the completed 2026 Miami and Abu Dhabi weekends confirmed 22 ordered drivers per session, including sprint qualifying and sprint at Miami. The API has not been verified during a running session; it may expose a stale grid or change its format without notice. It remains experimental until real running-order changes, final transition and ordinary sports rotation are physically verified. A successful historical response or simulated session is not proof of live classification updates.

### How live maps work

OpenF1 location coordinates have an arbitrary origin. ULS therefore requests one bounded, completed, non-pit-out lap from the **current session**, validates that the trace is continuous and approximately closed, and scales/rotates it to fit the matrix. A circuit may not appear until a suitable lap is available. It then requests bounded recent locations, using the identical coordinate transform for every car. A new session discards the old geometry.

Motion is based on observed positions, interpolated only between closely spaced samples. Maps use an additional 20-second playback buffer beyond the configured spoiler delay to cover the 15-second polling interval and avoid inventing future positions. A car disappears when observations are stale (three seconds relative to the map playback time). If no fresh locations remain, the map slot is removed, but the live leaderboard is unaffected. A missing or failed location feed does not prevent timing updates. Actual location accuracy and trace coverage depend on OpenF1, and dots do not represent lane-level positions.

### Configure optional live access

In **Sports → Configure Sport → Formula 1**, find **OpenF1 live account**. Enter the username and password issued by OpenF1 (not your ordinary Formula 1 streaming/account login), then select **Save account**. **Test sign-in** verifies that OpenF1 accepts the saved credentials for an access token. This does not guarantee live-session permissions; those must still be validated during a live session. The panel reports whether credentials are configured but never displays the saved username, password or token.

Credentials are stored separately in `/etc/uls/account-private/openf1.json` with owner-only (0600) file permissions. This file is not encrypted at rest and is not included in portable backups. Use the password-protected dashboard over a trusted local network, or deploy HTTPS before using it over an untrusted network; the default ULS HTTP connection is not encrypted. The running feed picks up the account on its next request without a restart. **Remove saved account** deletes this file. If an environment account was already present, removing the saved account reverts to that account. The new directory is separate from root-only Wi-Fi recovery secrets. A dashboard account saved by an earlier unreleased v0.10.0 candidate must be re-entered once; the old file is not read or copied automatically. Once the new account works, an administrator can delete only the obsolete `/etc/uls/secrets/openf1.json` file if it exists. Do not modify or remove the recovery hotspot password or its containing directory.

#### Alternative: systemd environment account

The existing manual environment-file setup remains supported. A dashboard-saved account takes precedence. If you prefer the manual approach, create a root-only environment file (do not overwrite an existing file that already contains your account):

```sh
sudo install -m 600 -o root -g root /dev/null /etc/uls/openf1.env
sudoedit /etc/uls/openf1.env
```

Add the two environment variables with your own values and systemd-compatible quoting:

```ini
ULS_OPENF1_USERNAME=your-account
ULS_OPENF1_PASSWORD=your-password
```

Use `sudo systemctl edit uls-web.service` to add this drop-in:

```ini
[Service]
EnvironmentFile=-/etc/uls/openf1.env
```

Run `sudo systemctl daemon-reload` and `sudo systemctl restart uls-web.service`. Environment credentials are not shown in the configurator or serialized into ULS settings or portable backups. Do not commit them. No account is required for the calendar and championship screens or synthetic race.

## Release validation

The operator confirmed Formula 1 operation on the development Pi and physical Pi 3, including the synthetic session and previously reported animated demo map. The final candidate preserved existing board functionality. Live-provider timing is released as experimental, not certified against a real live weekend. Continue the following validation when a real session is available:
- With simulation disabled, verify actual Jolpica responses, the next race/session time, geometry, championship tables and results on the Pi.
- With OpenF1 credentials absent, opt into ESPN and verify that an actual session enters live priority, that multiple running-order changes appear, and that the board leaves live mode at the finish. Disable fallback if ESPN supplies only a frozen grid.
- During an actual session, verify authenticated OpenF1 integration, flags, positions, gap/tire data, same-session map calibration and dot movement, and final/idle handoff. Automated tests mock the API and cannot confirm account permissions or a real live weekend.
- Future enhancements: circuit weather, starting grid, pit/fastest-lap/overtake notifications and recorded historical session playback. None are implied by synthetic replay or static circuit outlines.

ULS is independent and is not an official Formula 1, Petrol Vibes or data-provider product. Review provider terms before enabling or redistributing data.
