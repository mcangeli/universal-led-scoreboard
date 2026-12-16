# Universal LED Scoreboard

Universal LED Scoreboard is a Raspberry Pi application for a **64×32 RGB LED matrix**, combining live sports scores, standings, a clock, weather and news in one configurable display. A password-protected web dashboard controls the board, while a browser preview works without physical matrix hardware.

## Features

- **Sports:** MLB, NHL, NBA, WNBA, NFL, FBS college football, MLS, NWSL and English football (Premier League, Championship, League One and League Two).
- **Motorsport (v0.10.0):** [Formula 1](docs/F1-MOTORSPORT.md) includes session countdowns, driver and constructor standings, race results, circuit outlines, experimental optional live timing and race simulation. [NASCAR Cup Series](docs/NASCAR-MOTORSPORT.md) adds race countdowns, driver points, results, optional headlines, experimental keyless ESPN classifications and an animated synthetic oval.
- **Games:** Scheduled, live and final score screens, league-appropriate clocks and game details, favorites and multi-sport rotation.
- **Priority:** Eligible live games take precedence over final/scheduled games and supplemental content, except for opt-in [scheduled plugin overrides](docs/PLUGIN-DEVELOPMENT.md#opt-in-scheduled-overrides-and-cached-providers-v096). Final and scheduled games return when no eligible live games remain; standings share idle slots with scheduled and final scores.
- **Standings and alerts:** Configurable standings for MLB, NHL, NBA, WNBA, NFL, MLS, NWSL and English football, plus optional scoring notifications. Availability and detail depend on the upstream providers.
- **Extras:** Configurable news sources, time and weather, team colors, brightness and matrix settings.
- **Administration:** Browser dashboard, board preview, Wi-Fi management, service controls and preflight-tested software updates. v0.11.0 adds guided setup, health diagnostics, a cleaner update-branch picker, catalog discovery and timed brightness controls.
- **Optional installation reporting (v0.10.0):** Off by default; administrators may choose to contribute to aggregate active-installation counts.

### Installation reporting and privacy

Reporting is disabled by default. No report is sent unless an administrator explicitly opts in to a configured HTTPS receiver under **System → Optional installation reporting**. The board sends only a random installation ID, ULS package version and schema version approximately every six hours. It does not send board settings, Wi-Fi credentials, location, hostname or display contents. The default recipient is the official [ULS website](https://uls.dadstoolbx.com/#privacy). Cloudflare and hosting infrastructure may process connection IP addresses and maintain security or network logs independently of the reporting database. The official reporting database contains no raw connection IPs and publishes only aggregate activity counts. A self-hosted operator may set `ULS_REPORTING_URL` in the ULS web service environment to another valid HTTPS heartbeat endpoint; explicitly setting it to an empty value disables outgoing reporting. Reports are sent only to the recipient recorded in the administrator's saved consent; opting in to a different recipient replaces the local reporting ID.

Opting out stops future requests and removes the local reporting ID; a request already in progress may finish. A participating installation is counted only within the relevant activity window, not as a verified physical board or a permanent registry.

[Current roadmap](docs/ROADMAP.md) · [Stable release checklist](docs/RELEASE-PROCESS.md) · [Historical roadmap to v1.0](docs/V100-ROADMAP.md) · [Setup guide and health diagnostics (v0.11.0)](docs/SETUP-AND-HEALTH.md)

## Native plugins

ULS includes a bundled **Hello World** reference screen and supports independently maintained native screen plugins through the dashboard Plugin Manager. New plugin authors should start with the [bundled Hello World walkthrough](plugins/hello-world/README.md) and [native plugin developer guide](docs/PLUGIN-DEVELOPMENT.md), which document TOML manifests, settings schemas, Python framebuffer rendering, GitHub publishing, testing and runtime limits. External plugin updates are separate from ULS Core updates. See the [future-plugin roadmap](https://github.com/mcangeli/uls-plugins/blob/main/ROADMAP.md). Plugins execute trusted Python code; the subprocess boundary is not a security sandbox.

The official Plugin Manager catalog supports search, categories, installed and newer-listed-version filters, and static 64×32 example frames produced from synthetic data. Catalog metadata is advisory: review the pinned source and manifest before installing or updating. Browsing never executes downloaded plugins. Unknown or custom plugins remain reviewable without a preview. The catalog falls back to its last-good cache or bundled snapshot when offline.

## Third-party data sources

ULS uses external sports, weather, and news endpoints. **These endpoints can change or stop working without notice**, and their availability does not imply permission for every type of use. Users enable and access third-party services **at their own discretion and responsibility**, subject to each provider's current terms, licensing, attribution, and rate limits. ULS is unofficial and is not endorsed by the leagues or providers.

See the [current endpoint inventory and detailed usage notice](docs/DATA-SOURCES.md), including the specific URLs used by each supported sport.

## Requirements

- Raspberry Pi Zero 2 W, Pi 3, Pi 4 or Pi 5; hardware and performance may vary by model.
- **Raspberry Pi OS Lite 64-bit Trixie**. Bookworm is not supported.
- For physical output: compatible 64×32 HUB75 RGB matrix, separate appropriate power supply and supported RGB matrix HAT/interface.
- Network access for sports data, weather, news and dashboard administration.

The browser-only emulator does not require a matrix or HAT. Do not connect or disconnect matrix wiring while powered.

## Installation

**Install from stable `main` for production.** Use a versioned development branch only for deliberate candidate testing. Choose one mode below and use a regular sudo-enabled account. See the [physical acceptance checklist](docs/V100-RC-CHECKLIST.md) and [one-time updater bootstrap](docs/UPDATER-BOOTSTRAP.md).

Fresh recovery Wi-Fi uses `Universal-LED-Setup` with public password `ULS-Setup`. Change it under **Wi-Fi & Hotspot** on your trusted LAN before disconnecting. Keep the administrator password separate. [Recover without a panel](docs/INSTALLATION.md#recovery-hotspot-provisioning).

The supported installation uses `scripts/install-system.sh` and provisions `uls-web.service` and, in physical mode only, `uls-matrix.service`.

Start with a fresh Raspberry Pi OS Lite Trixie 64-bit image, configure SSH/networking and install Git:

```bash
sudo apt update
sudo apt install -y git
git clone --branch main https://github.com/mcangeli/universal-led-scoreboard.git
cd universal-led-scoreboard
```

For a physical 64×32 matrix with a compatible Adafruit HAT mapping:

```bash
bash scripts/install-system.sh --mode physical --branch main
```

At the wiring prompt, choose **1 — Standard** for an unmodified Adafruit HAT or Bonnet. Choose **2 — Quality** only with the GPIO4–GPIO18 jumper already fitted. Quality selects Adafruit HAT PWM and disables onboard audio. Answer **y** to reboot when prompted. The panel starts after reboot. Reconnect over SSH and run `sudo ulsctl health`.

For browser-only use:

```bash
bash scripts/install-system.sh --mode emulator --branch main
```

The installer prompts for an administrator password (minimum 12 characters), runs validation and provisions the services. Physical-mode defaults, including mapping and GPIO timing, must be checked against your hardware. For branch-specific testing, consult the installer options and [installation guide](docs/INSTALLATION.md); use a stable release for production deployments.

Open `http://<pi-host>:8080/` on your local network, then sign in with the administrator credentials created during setup.

## Configure and operate

1. In **Sports & Rotation**, enable leagues, choose favorites and game-selection mode, and set rotation intervals. Enable **College Football** to choose favorite FBS schools by conference and see their regular-season, bowl, and playoff games. Under **Rotation**, set the maximum idle content wait (300 seconds by default). For English football, choose divisions and clubs.
2. Under **Display Settings**, adjust colors, matrix settings, time, timezone and weather. OpenWeatherMap requires your own API key; Open-Meteo is also available.
3. Under **Content & News**, enable individual sports headlines, including separate Premier League and EFL feeds, and add optional RSS/Atom feeds. Enable league-specific standings on the relevant league settings pages; global standings timing is under Content & News.
4. Use **Open Board View** to inspect the 64×32 display in a browser.
5. Under **System → Software Updates**, check for updates and install a compatible branch or release. Use `main` for stable releases; the branch picker keeps the installed branch and newest numerically versioned development branches visible, with older branches available under **Show all branches (advanced)**. Development branches are for testers, and unsafe downgrades remain blocked. Candidate tests run before deployment; installed settings under `/etc/uls` and state under `/var/lib/uls` are preserved.

Live games take priority over idle content. Scoring alerts can interrupt any screen. During idle time, the board schedules upcoming and final scores, standings, clock, weather, countdown, individual news sources, and eligible plugins using their configured durations. The dashboard reports current selection, overdue sources, and capacity warnings. See the [fair rotation configuration and troubleshooting guide](docs/FAIR-ROTATION.md).

### Service commands

```bash
sudo ulsctl status
sudo ulsctl health
sudo ulsctl logs
sudo ulsctl restart
```

The physical matrix shows a startup splash before normal frames. If the display appears blank immediately after boot, allow startup to finish and then check health and logs.

### Development tests

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
python3 -m universal_led --output splash.ppm
```

## Troubleshooting and security

- **Dashboard unreachable:** Confirm the Pi's IP address, network connection and `uls-web.service` status. The default dashboard port is 8080.
- **No sports pages:** Check enabled leagues, favorites, game-selection mode and live-game priority.
- **No weather/news:** Verify the provider, location, feed configuration and network connectivity.
- **Matrix not displaying:** Check physical-matrix enablement, mapping, power and `sudo ulsctl logs`.
- **Update failed:** Read the updater's preflight log; a failed candidate validation should leave the running installation unchanged.

The web configurator uses HTTP on the local network. **Do not expose port 8080 directly to the internet** without HTTPS and appropriate access controls.

For more detailed setup and recovery instructions, see [Installation and first-run guide](docs/INSTALLATION.md), [Hardware support](docs/HARDWARE-SUPPORT.md), and [Dashboard updater](docs/DASHBOARD-UPDATER.md).

## Original projects and credits

Universal LED Scoreboard draws inspiration and foundational design ideas from these open-source scoreboard projects. They remain independent projects; their original authors deserve credit:

- [MLB LED Scoreboard](https://github.com/MLB-LED-Scoreboard/mlb-led-scoreboard)
- [NBA LED Scoreboard](https://github.com/m0ranwad/nba-led-scoreboard)
- [NFL LED Scoreboard](https://github.com/mikemountain/nfl-led-scoreboard)
- [MLS LED Scoreboard](https://github.com/alexanderthebadatcoding/mls-led-scoreboard)
- [NHL LED Scoreboard](https://github.com/falkyre/nhl-led-scoreboard)
- [rpi-rgb-led-matrix hardware driver](https://github.com/hzeller/rpi-rgb-led-matrix)

See [LICENSE](LICENSE) for this repository's license. Reused code, artwork, logos and data feeds may have additional licensing or attribution requirements.

Enable the optional 3-day forecast under **Display → Time & Weather**. It shows the next three local days together and uses one 15-second idle slot.

**Matrix Hardware → Brightness presets** fills the normal and night brightness inputs for a bright room, indoor use or low light; explicitly save and apply the settings to use them. **Temporary Brightness** requests a physical level for 15, 30, 60 or 120 minutes without restarting either service or changing the saved schedule. Choose **Resume Schedule** to cancel. Expiry uses a boot-local monotonic deadline, and a reboot clears the request. The browser preview is not a brightness-calibrated hardware simulation; the dashboard reports the requested level, not a measured physical intensity.

A small red pixel in the bottom-right corner of the matrix and browser preview means a newer commit is available on the installed update branch. ULS checks at startup and about every six hours. Use **System → Software Updates** to review and install it.

## Changelog

See the [Changelog](CHANGELOG.md) for release notes.
