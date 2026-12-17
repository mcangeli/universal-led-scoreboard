# Changelog

## v1.2.0 (development candidate — first responsive display increment)

- Add bounded logical dimensions, shared anchors/regions, text measurement and safe integer-pixel frame fitting. Keep the physical PPM reader locked to 64×32.
- Add four read-only emulator profiles with explicit fallback labels, and native MLB Colors preview layouts as an initial migration pilot. No saved resolution, hardware or plugin changes.
- Document emulator verification and remaining migration work in [Responsive Display](docs/RESPONSIVE-DISPLAY.md). Validation: 2,154 tests run (2,139 passes, 15 expected skips, zero failures) on Python 3.12; operator validation pending.

## v1.1.1 (2026-12-15)

- Move official plugin previews into plugin-owned assets and a backward-compatible preview-enabled catalog. Cache validated 64×32 PNG previews with catalog data, show offline fallback and installed third-party package previews, and avoid executing plugin code during browsing. Add the missing Countdowns preview.
- Validation: Core 2,146 tests run (2,131 passed, 15 expected skips, zero failures); plugin repository 87 tests passed. Countdowns preview confirmed on the development Pi (scorbrd-dev).

## v1.1.0 (2026-12-15)

- Add opt-in FBS college football scores to Sports & Rotation. Pick multiple favorite schools from the conference-grouped roster and choose Favorites Only, Favorites First, or All Games. Live, scheduled, and final scores share the existing football layout and board rotation.
- Verified Kennesaw State–Tulsa in pregame and live rotation on the development Raspberry Pi, including score, clock, possession, down, and yards to go.

## v1.0.0 (2026-12-14)

- Offer Standard or Quality wiring during physical installation. Quality selects Adafruit HAT PWM for a fitted GPIO4–GPIO18 jumper, backs up boot configuration, disables onboard audio and defers panel startup until reboot. The operator confirmed Quality wiring on a fresh Raspberry Pi 3 physical installation, with GPIO slowdown set to 2.
- Repair restrictive modes left behind by earlier dashboard rollbacks before upgrading, then verify runtime access as uls. The [bootstrap](docs/UPDATER-BOOTSTRAP.md) also recovers installations with an unhealthy web service.

- Fresh installations use Universal-LED-Setup with the public password ULS-Setup. Change it on a trusted LAN. The authenticated dashboard can reveal, change and reset the recovery password. Upgrades preserve customized credentials and repair incomplete profiles from the private fallback.
- The updater handles absent matrix units, checks deployed files as the service account and restores a verified checkout once after failure. Affected Pi installations need the [one-time bootstrap](docs/UPDATER-BOOTSTRAP.md).
- Automated validation ran 2,133 tests with 2,118 passes, 15 root-only skips and zero failures. The operator accepted the release candidate after a successful fresh physical installation and guided setup on a Raspberry Pi 3. A second installation on a new system also succeeded. Extended soak and recovery checks remain open. See the [acceptance record](docs/V100-RC-CHECKLIST.md).

## v0.12.0 (development candidate)
- Handle absent emulator matrix units, verify application reads as uls and limit rollback to the parent shell. See [bootstrap instructions](docs/UPDATER-BOOTSTRAP.md) for affected systems. Automated validation ran 2,119 tests with 15 skips and no failures.

- Harden dashboard and CLI update coordination: root-owned update status, logs and shared lock outside the runtime/data directories writable by the web service. Bind the validated branch to a single detached systemd job rather than a separate mutable target request; retire the redundant sudo launcher. Preserve historical logs in their old location without copying them into the privileged state directory.
- Detect interrupted persisted update jobs using the observed systemd service state, keeping the previous log available without rewriting it or claiming recovery. Root-only updater state migration, actual systemd scheduling, interrupted upgrades and rollback on hardware still require validation.

- Make selective portable settings restores recoverable after process or power interruption: serialize portable writes, durably record and checksum the original configuration before replacement, and replay interrupted transactions at web-service startup. Reject corrupt or unsafe recovery snapshots before changing any files; preserve the journal for manual diagnosis. Hardware, network and administrator settings remain outside the transaction.

- Verify the previous Git branch and commit before running any rollback helpers, report independent rollback failures explicitly, and require two successful local HTTP health checks with an active web service. Attempt recovery on graceful interruption during installation; abrupt power loss or forced termination during a software upgrade still requires manual diagnosis.
- Make early installer resume prompt for missing administrator credentials and initialize the first-run guide when appropriate without resetting existing credentials or guide progress. Keep the hotspot secret directory outside web-owned permission repair; preserve the existing recovery profile and repair historical hotspot secret ownership.

- Expire cached MLB, NHL, NBA, WNBA, NFL and soccer score snapshots after three configured polling intervals (minimum three minutes), whether polling failed or silently stalled. Retain last-good raw snapshots for recovery and diagnostics, but withhold expired pages from both live and idle rotation. Successful refreshes restore their normal eligibility; motorsport retains its existing separate live snapshot age/delay rules. MLB freshness tracks authoritative schedule success, not repeated cached reads or pitch-detail requests. Report expired snapshots in the dashboard, and include MLB in the stalled/dead-worker checks.
- Isolate plugin scheduling and invalid duration errors from the global frame publisher, retry with bounded cooldown, and quarantine after three failures just as for failed renderers. Healthy content and live scores remain eligible.

Validation: 2,114 tests run (2,099 passed, 15 expected skips, no failures). Includes temporary real Git rollback repositories, failed rollback steps, readiness failures, simulated installer resume, and abrupt subprocess-exit settings restore/recovery tests. Operator confirmed the first two v0.12 development upgrades (060c8de and 2755ab4 on scorbrd-dev), plus continued board operation during a blocked internet connection and recovery after access was restored. Extended stale-live and plugin failure cases are covered by deterministic tests. Offline cold boot, real rollback, fresh-card installation and restart/restore validation remain pending.

## v0.11.0 (2026-12-14)

- Publish the v1.0 roadmap with onboarding, reliability, hardware qualification and feature-freeze gates.
- Add an authenticated six-step guided setup. Fresh system installations open it automatically; existing installations can start it voluntarily. Save, defer and resume guide progress without resetting settings, changing Wi-Fi or enabling reporting.
- Add a read-only health page covering services, frame freshness, local resources, network links, cached sports and news worker status, scheduler capacity, and plugin failure summaries. A local, allowlisted JSON report excludes credentials, identifiers, raw logs and private provider details.

- Simplify the update branch picker: label stable main, retain the installed branch, expose the newest numerically versioned development line, and keep older branches in an advanced view. Explicit branch choices persist during rechecks; status distinguishes a switch from an update on the installed branch. Existing compatibility and fast-forward guards remain unchanged.

- Improve official plugin discovery with a searchable, responsive catalog, categories, installed/newer-listed-version filters and synthetic 64×32 previews rendered from a reviewed plugin snapshot. Update the offline fallback to all six official plugins. Catalog compatibility metadata is advisory; pinned manifest review still precedes installation/update. Unknown and custom plugins remain reviewable, and no downloaded plugin code runs during browsing.

- Add Bright Room, Indoor and Low Light matrix brightness presets that fill the normal/night fields without saving. Add authenticated temporary brightness requests for 15, 30, 60 or 120 minutes, with immediate cancellation and monotonic expiry. The physical worker redraws unchanged frames without restarting, resumes the current saved schedule at expiry, and ignores malformed or absent runtime state. No saved settings, display rotation or live-game rules change.

Validation: 2,069 tests run (2,054 passed, 15 expected skips, no failures). New tests cover authenticated routes, setup persistence, no configuration writes, the guide's front-end flow, report redaction, numeric branch ordering, advanced selection, installed-branch status, catalog search, snapshot previews and advisory update/compatibility metadata, brightness presets, authenticated timed override, expiration and physical-worker redraw. Operator confirmed that the Health and Setup Guide pages load, the updated branch picker works, and temporary physical brightness works correctly (2026-12-14). Fresh-install qualification, extended hardware testing and individual physical catalog checks remain part of the v0.12/v1.0 reliability roadmap.

## v0.10.0 (2026-12-14)

- Native Formula 1 sport with an opt-in settings panel, local-time session countdowns, offline circuit maps, driver and constructor standings, latest race results and optional F1 news.
- Optional authenticated OpenF1 timing for practice, qualifying, sprint and race, with paged driver positions, gaps, tire compounds, race-control alerts, spoiler delay and optional exclusive live priority.
- Deterministic synthetic race simulation (DEMO), cached background providers and safe stale-feed recovery; no network requests during framebuffer rendering.

- Animated live circuit maps: separate fair live slots, same-session lap-derived geometry, colored observed car locations with bounded interpolation, favorite and leader highlights, and spoiler-safe buffering. Maps fail independently of timing and drop stale cars. DEMO now uses a moving five-car Miami circuit and reacts to the simulated flags.

- Fix simulated map eligibility on real hardware: use one timestamp for sample creation and eligibility rather than rejecting freshly generated locations as future data. Regression exercises an advancing clock through the real scheduler.

- Add OpenF1 account configuration to the authenticated Formula 1 settings: write-only username/password, private owner-only storage, optional sign-in test and removal, environment fallback, and immediate token refresh on account changes. Credentials remain separate from portable settings.

- Add opt-in experimental ESPN classification fallback: no account required, explicit individual session status and ordered competitors, cached background polling, source/status diagnostics, and no synthetic gaps or map locations. Completed Miami and Abu Dhabi 2026 responses verified; actual live changes remain unverified.

- Native NASCAR Cup Series: independently configurable countdown, championship points, results, NASCAR Cup RSS, keyless experimental ESPN classifications, broadcast delay, fair live/idle rotation and a locally simulated race with flag alerts and animated oval. Verified historical 2026 ESPN race/points responses; actual live timing and car positions remain unverified/unavailable respectively. Added a bounded 2027 Daytona opening-race countdown seed while ESPN has no upcoming season events.

- Optional consent-bound installation heartbeat with a standalone aggregate 24-hour/7-day stats API, eight-day retention, and an isolated read-only simulated public demo. Reporting remains off by default; see [installation reporting and privacy](README.md#installation-reporting-and-privacy).

- Fix saving installation reporting consent on system installations: use a private ULS-service-owned directory separate from root-only Wi-Fi recovery secrets. Previously saved development-candidate consent is not imported; fresh opt-in is required.

- Fix dashboard OpenF1 account storage on system installations: keep the owner-only credential file outside the root-only Wi-Fi recovery secrets directory. Environment accounts and credential removal remain supported; older candidate dashboard accounts require one-time re-entry.

- Operator verified the complete opt-in reporting path from the development Pi to the public aggregate website counters (2026-12-14).

- Configure the official ULS receiver by default for new and existing installations without sending any report or generating an ID before explicit opt-in. Preserve consent and identity for existing opt-ins to that same recipient; empty or invalid overrides fail closed. Document infrastructure privacy limitations.

- Sports and custom RSS news slots now advance to the next headline as soon as one horizontal scroll or paged pass finishes, using the remaining slot time without extending it for subsequent headlines. Feed positions remain independent across appearances, cache refreshes and live-game interruptions. Previously validated on the physical board (2026-12-11).

Validation: 2,041 automated tests run (2,026 passed, 15 expected skips, no failures); all 90 public demo frames rendered. The operator confirmed the development Pi and physical Raspberry Pi 3 installation, Formula 1 and NASCAR operation, heartbeat reporting and preservation of existing functionality (2026-12-14). The rate-limit-protected public endpoint rejected malformed heartbeats and returned aggregate statistics after updating. **Actual live OpenF1 and ESPN motorsport sessions remain experimental and unverified** until the next races; the published release does not claim live-provider validation. See [Formula 1 setup and validation](docs/F1-MOTORSPORT.md) and [NASCAR Cup setup and validation](docs/NASCAR-MOTORSPORT.md).

## v0.9.9 (2026-12-10)

- Automatic matrix dimming: optional local fixed-time or sunset-to-sunrise schedules, with configurable night brightness. Solar mode resolves the saved Weather ZIP/location once and evaluates locally, even offline. The matrix redraws at transitions without restarting or interrupting rotation.
- Configurator brightness preview evaluates proposed settings at the current or an arbitrary local date/time without affecting GPIO or persisted settings.

- Configurator recovery preview simulates numbered 64×32 setup screens without hardware or network changes; an active-hotspot preview shows the actual SSID and IP with its password hidden.
- Physical 64×32 Wi-Fi recovery pages display the active setup hotspot's actual SSID, case-sensitive password and local configurator IP/port; long credentials use numbered pages. Credentials are excluded from the public board preview and normal framebuffer.
- Standard installation and updates enable the existing conservative hotspot recovery timer and private display status timer. Connected Ethernet, client Wi-Fi, active AP sessions and pending rollbacks are preserved.
- Successful Wi-Fi switches from the recovery AP verify the target client and local IPv4 address before canceling rollback, without relying on the phone remaining connected to the hotspot.
- Wi-Fi settings now report configured/active hotspot state and prevent changing the AP password during a setup session.

Validation: 1,968 core tests run (1,953 passed, 15 expected skips, no failures). The operator confirmed automatic dimming and Wi-Fi recovery on the physical Raspberry Pi 3, and confirmed that the Flightwall plugin obeys live-game priority rules (2026-12-10).

## v0.9.8 (2026-12-09)

- Searchable multi-selection for native plugin settings, backed by bounded provider catalog data.
- Scheduler appearance identity and elapsed time for independent native plugin animations.
- GitHub review recognizes installed plugin IDs and offers an in-place update, including reviewed branch changes in the same plugin directory.
- Theme Park Wait Times v0.3.1 supports worldwide parks, multi-park rotation, independent park and attraction marquees, and stationary wait times.

Validation: 1,931 core tests (15 expected skips, no failures), six theme park/catalog tests passed. The operator validated multi-park selection, rotation, both scrolling names, static waits and plugin updates on the development Pi. Physical live-sports interruption and resumption remain pending; automated priority regressions passed.

## v0.9.7 (2026-12-07)

- Fix idle rotation so a favorite sport cannot consume the maximum-wait budget by repeating ahead of plugins and other longer-waiting sources.

- A full-width, mobile-friendly grouped plugin settings editor with clear rotation, scheduling, screen, data source, home and simulation sections where applicable; existing plugin schemas and saved values are preserved.
- Plugin settings show a snapshot of enablement, idle eligibility, current display and last successful appearance to help troubleshoot missing screens.
- Clarify appearance spacing as a preference subject to the maximum-wait scheduler.

The v0.9.7 regression suite ran 1,927 tests with 15 skips and no failures. The operator confirmed the cleaner settings layout and restored plugin rendering on the production Raspberry Pi 3.

## v0.9.6 (2026-12-07)

- Opt-in calendar windows and exclusive display override days for native screen plugins, using the board timezone. Concurrent overrides rotate fairly; ordinary priorities resume outside the window or if an override fails.
- Optional isolated background refresh for plugins with cached data; the frame publisher never fetches provider data.

- Horizontal news tickers continue scrolling and repeat with a small gap if the headline finishes before the slot ends, rather than freezing on the final words.

The scheduled override was verified on the physical Raspberry Pi 3 by the operator. The v0.9.6 regression suite ran 1,919 tests with 15 skips and no failures.

## v0.9.5 (unreleased)

- Optional horizontal headline scrolling with a fixed source label and slot timing that allows each headline to finish.
- Rotation diagnostics show slot durations, cycle length, and separate wait and error states.
- Dashboard shows web preview and physical matrix service status separately.
- A bottom-right red pixel on the matrix and browser preview signals an available update on the installed branch. Installation remains manual.

The Pi updater preflight on `c61094d` ran 1,909 tests with 15 skips and no failures, then installed the build with settings and state preserved. The operator confirmed horizontal headline readability on the preceding candidate and verified that the update indicator appears when a newer commit is available and clears after installing it.

## v0.9.4 (2026-12-03)

### Added

- Optional three-day forecast card with condition icons and daily highs and lows, alongside current weather in idle rotation.
- Unified production idle rotation for eligible games, standings, clock, weather, countdown, individual sports and custom RSS feeds, and native plugins.
- Configurable maximum idle content wait, defaulting to 300 seconds, with dashboard diagnostics for eligibility, last display, overdue content, capacity, and live or scoring interruptions.

### Fixed

- Reuse standings pages until cached rows change and synchronize eligibility once per frame for each rotation.
- Live games rotate by fixture across and within enabled sports. Scoring alerts and live games pause idle content, and final scores observed at completion retain a full idle slot opportunity.
- The public board preview reads the same successfully published frame as the matrix. Repeated requests and feed refreshes preserve active slot timing, headline position, and display accounting.
- Isolated provider and plugin failures leave healthy sources in rotation. News caches are bounded per source so a large feed cannot consume another source's space.
- Wi-Fi rollback retains the original state file identity across its delay, including when the filesystem quickly reuses released inodes.

- Fixed the Sports → Rotation tab so the maximum content wait setting and Save Sport Settings button are visible.

### Validation

- Release candidate `47fc6d5`: the operator reported 1,888 tests passed, 0 failed, and 15 skipped.
- On a Raspberry Pi 3, the operator confirmed that the physical panel resumed idle rotation after the live games ended and that AP News appeared alongside other news sources. A read-only browser preview check showed an NBA news headline during idle rotation.
- The Pi 3 dashboard updater preflight for `a10dfb0` ran 1,903 tests with 15 skips and no failures, then installed the update with settings and state preserved.
- The operator confirmed the three-day forecast and idle rotation in the updated v0.9.4 candidate. Seven targeted forecast and rotation tests passed locally.

## v0.9.3 (2026-11-21, release candidate)

### Fixed
- Global idle rotation now displays enabled clock and weather pages even when the multisport scheduler selects standings, upcoming games or native plugins. Live games and scoring alerts retain priority.
- Missing weather snapshots do not prevent the clock from appearing.
- Avoid unnecessary cross-sport game probes when clock/weather configuration is absent.

### Validation
- Raspberry Pi 3 dashboard updater successfully installed maintenance commit `df89426` after **1,824 tests passed (15 skipped)** on November 21, 2026; settings and persistent data were preserved.
- Operator confirmed the physical matrix displays clock and weather alongside idle content.
- Release metadata change requires a final updater preflight before tagging.

## v0.9.2 (2026-10-22, released)

### Fixed
- Live-game rotation eligibility and continuation across enabled sports after other games reach final status; prevents a completed game from suppressing remaining live games.

### Clean-install validation
- Raspberry Pi 5, freshly imaged Raspberry Pi OS, emulator mode: installed `main` at merge commit `44fe811` (`v0.9.2`), clean working tree, web service running and web endpoint healthy.
- Operator-reported full regression suite: **1,809 tests clean** on October 22, 2026.
- The installed package's `universal_led.__version__` still reported `0.9.0` at this tag; the maintenance branch corrects this metadata to `0.9.2`. The existing release tag remains unchanged.
- Browser preview, backup restore, and physical-matrix acceptance were not part of this clean-image validation.

## v0.9.0 (historical release-candidate notes, updated 2026-10-21)

### Added
- Dynamic team registry groundwork for league/team selection and evolving sports catalogs.
- Native third-party Plugin Manager with reviewed GitHub sources, commit-pinned installation/update, enable/disable, settings validation and isolated screen rendering.
- Preferred `uls-plugin.toml` manifests alongside backward-compatible `uls-plugin.json` support. Packages containing both are rejected.
- Native plugin authoring documentation and the existing bundled Hello World reference: [developer guide](docs/PLUGIN-DEVELOPMENT.md) and [Hello World](plugins/hello-world/README.md).

### Improved
- Official plugin catalog now supports validated remote discovery, cached offline access, bundled fallback, and manual refresh.
- Supplemental native plugin screens interleave with normal scoreboard content instead of displaying consecutively; live-game preemption is retained.
- Plugin Manager includes manual Daily Calendar cache invalidation. Google ICS feed publication delays are upstream and cannot be bypassed by this action.
- Transactional plugin replacement and preserved external settings across updates.
- Removed abandoned Bullpen compatibility scaffolding. Existing Bullpen plugins must be converted to native ULS plugins; their original repositories remain independent.

### Validation and release gates
- Pi 5 updater preflight on commit `bea17cc`: **1,782 tests run, 15 skipped, no failures**, and successful fast-forward installation; `/etc/uls` and `/var/lib/uls` preserved.
- User confirmed external Swimming Fish successfully updated to a TOML-only manifest and continued rendering.
- The bundled Hello World was already installed and running. Its documentation was expanded; it was not replaced.
- On October 21, 2026, the operator confirmed successful updates on **both Pi 3 and Pi 5** after the plugin-rotation and offline-catalog fixes. Latest 0.9.0 candidate preflight: **1,798 tests, 15 skipped, zero failures** at `928fb8a`; updater preserved settings and state. Favorite-team persistence through Pi 3 reboot and the official three-plugin catalog UI were operator-confirmed.
- Automated plugin lifecycle and failed-update rollback, including enabled-state and registry preservation, passed. Manual destructive plugin lifecycle and offline hardware testing remain unverified; release tag pending. See [v0.9.0 release checklist](docs/release-0.9.0-checklist.md).
- Native Magic Number and Green Monster conversions, and Google Calendar OAuth, are separate plugin releases, not Core 0.9.0 release gates. Automatic update notifications are deferred to v1.0.0.


## v0.8.0rc1 (release candidate, 2026-10-20)

### Added
- Unified, read-only dashboard overview for MLB, NHL, NBA, WNBA, NFL, MLS, NWSL and English football, including selected sport, live-game priority, feed state, game counts and last successful refresh.
- Per-sport feed health summaries distinguishing healthy, stale, error, starting, unavailable and disabled feeds. Staleness uses three configured refresh intervals, with a five-minute minimum; zero games is not a feed failure.
- Portable settings backup export and import for moving configurations between Raspberry Pis, including hostname-based export filenames and a recovery snapshot before restore.
- Dashboard regression tests for feed timestamp normalization, read-only presentation, scheduler visibility and health reporting.
- Content & News editing safeguards, including unsaved-change warnings, validated RSS source entries and news timing controls.
- NBA/WNBA key-moment scoring alerts (lead changes, fourth-quarter/overtime ties and eight unanswered points), instead of alerts for every basket.

### Fixed and improved
- Corrected 1970-era dates on non-MLB feed cards by converting monotonic worker timestamps to Unix time at the dashboard boundary without changing worker refresh scheduling.
- English football last-success display uses the oldest successful refresh across all four divisions, and waits for every division to report success.
- Compact enabled/healthy/stale/error/starting-or-unavailable totals above the sports cards.
- NHL goal alerts now retain goals whose score updates arrive after the clock has entered intermission; shootout score changes remain excluded.

### Validation and release gates
- Final user-reported Pi 5 regression baseline: **1,652 tests passed, 15 skipped** (October 20, 2026). Subsequent changes through this documentation update are documentation-only.
- User confirmed the recent v0.8.0 candidate installs successfully; installation method and whether it was a clean physical card were not specified.
- User accepted documented **release-candidate** exceptions: fresh physical-mode install, live post-deployment rollback, partial live-event observations, and unresolved third-party provenance/provider permissions. This is not general-availability clearance. See [release checklist](docs/V080-RELEASE-CHECKLIST.md).
- Raspberry Pi updater and dashboard validated by user: **1,614 tests passed, 15 skipped** on October 19, 2026. The unified dashboard and portable backup transfer between Pi 3 and Pi 5 were also confirmed working.
- The timestamp and health reporting updates were verified in the installed dashboard; backup export/import and restored settings were tested across devices.
- A real NHL goal interruption was observed on the physical board. NBA/WNBA key-moment filtering has automated coverage but still needs live-game observation. NFL touchdown-specific classification is not implemented; NFL currently announces generic score changes.
- Content & News dirty-state protections now handle failed loads and confirmed navigation discard, with regression coverage.
- Documentation refreshed with a dedicated [v0.8.0 acceptance checklist](docs/V080-RELEASE-CHECKLIST.md) and [third-party provenance register](docs/THIRD-PARTY-ATTRIBUTION.md). These documents track pending work; they do not certify physical installation or license compliance.
- Merged into `main` via PR #11 (`b9d165d`), tagged `v0.8.0-rc.1`, and deployed to production Pi 3 on October 20, 2026. Production updater preflight: **1,652 tests, 15 skipped, no failures**; settings and persistent data preserved. Physical display post-update observation was not separately reported. Accepted RC exceptions remain open.

## v0.7.0 (release candidate, 2026-10-19)

### Added
- League-specific standings configuration for MLB, NHL, NBA, WNBA, NFL, MLS, NWSL and English football, with idle-page rotation and cached provider refresh.
- Shared 64×32 scoring-alert cards with centered event labels; soccer goal alerts include current score and scorer when available.
- Separate Premier League and EFL headline controls. EFL news follows the enabled English football Championship, League One and League Two selections.
- Configurable delayed, postponed, rescheduled and suspended-game visibility during live-game rotation.

### Improved
- Live-game precedence over supplemental content, with finals and idle pages returning when no eligible live games remain.
- Browser board preview, dashboard settings organization and candidate-tested updater logs.
- MLB R/H/E spacing, standings/news sequencing and automatic-news provider error isolation.

### Validation and remaining acceptance
- Raspberry Pi dashboard updater: **1,503 tests passed, 15 skipped** on October 19, 2026, after EFL news integration. No test failures reported.
- EPL live clock, halftime, second half, stoppage time and final observed on the physical board.
- NWSL/WNBA standings controls and Premier League/EFL news switches confirmed working in the dashboard.
- Centered scoring alert and score/scorer integration covered by automated tests; updated card still awaits live physical-matrix observation. Other sports' scoring-event adapters have not all been verified live.
- Fresh-install retest intentionally deferred; previously completed clean-install and updater tests remain documented below.
- **Not merged or tagged.** Final regression after documentation/refactoring and explicit release approval remain pending.

## v0.5.0 (release candidate, 2026-10-17)

### Added
- MLS and NWSL 64×32 match screens, favorites, configuration, automatic news and multi-sport rotation.
- Soccer match clocks, stoppage time, halftime and final status handling; goal-event parsing and deduplication.
- ESPN soccer scoreboards as the validated baseline. League-specific feeds remain future work pending endpoint and licensing verification.

### Improved
- Live-game priority across enabled sports; supplemental clock, weather and news screens yield while eligible games are live.
- Contrast protection for dark MLB and NHL team colors, including configurable MLB palette pages.
- Browser preview framebuffer parity tests and additional multi-sport regression coverage.

### Validation and release gates
- Raspberry Pi 5: 1,043 tests passed, 15 expected skips, reported October 17, 2026.
- Raspberry Pi 3 preflight: web and matrix services active, web endpoint healthy and frames fresh.
- Production /etc/uls configuration, /var/lib/uls state and systemd services backed up; archive integrity checks passed.
- Pending: production installation, physical matrix acceptance for this candidate, live NWSL and scoring transitions, and final release tag. Automated fixtures are not a substitute for these observations.

## v0.4.5 (release candidate, 2026-10-17)

### Added and improved
- Web dashboard matrix hardware controls for enable/disable, brightness, mapping, and GPIO slowdown, with persisted settings.
- Browser-based software updates with branch selection, current release-family filtering, and optional full branch list.
- Live games take precedence over scheduled games and supplemental clock, weather, and news screens across enabled sports.
- Dashboard update progress, privileged helper installation, and saved matrix-state reconciliation.

### Safety and reliability
- Candidate code is fetched and tested before deployment; remote ancestry is checked after fetch.
- Older or divergent branch switches are rejected; required updater and matrix helpers are checked.
- Failed update branch requests are discarded; post-deployment rollback restores the dashboard helper installations.
- Fresh installer defaults to main and respects saved physical-matrix state.

### Validation and outstanding acceptance
- Raspberry Pi 3: **857 tests passed, 15 skipped** on October 17, 2026.
- Physical matrix controls, dashboard software updates, and rejection of an older unsafe branch verified on Pi 3.
- Isolated rollback test executes the recovery function with Git/service side effects stubbed; real post-deployment rollback remains unverified.
- Raspberry Pi 5: clean Raspberry Pi OS Trixie installation in emulator mode succeeded; dashboard/board display remained operational after reboot.
- Installer now explicitly installs NetworkManager and permits first-run credential creation.
- Outstanding: clean physical-driver installation, license/attribution review, and release tagging. No merge to main yet.

## v0.4.0 (2026-10-16)

### Added
- NFL scoreboard with 64×32 scheduled, live, final, possession, down and distance views.
- NFL favorite teams, game-selection mode, refresh and rotation settings.
- ESPN NFL RSS headlines with an independent news toggle.
- Empty-game skipping in multi-sport rotation and backward-compatible NFL settings defaults.

### Validation
- Raspberry Pi 3: **780 tests passed, 15 skipped, no failures**. Both web and matrix services active with fresh framebuffer.
- Live NFL news and Sunday game transitions remain to be observed on the physical matrix.
- Merged into `main` via pull request #4 (merge commit `8397f9d`).


## v0.3.0 (2026-10-16)

### Added
- NBA and WNBA scoreboard modules with scheduled, live and final game displays for 64×32 RGB LED matrices.
- Configurable NBA and WNBA favorite teams, game selection modes, refresh and rotation intervals, and sport enablement through the web dashboard.
- NBA and WNBA automatic news providers with independent enable/disable controls, integrated into the shared headline rotation.
- Pregame win-loss records for NBA and WNBA when supplied by the game feed.

### Improved
- NHL scheduled-game displays show team records when available, with a safe fallback when absent.
- Shared multi-sport rotation and settings migration accommodate NBA and WNBA while preserving older configurations.

### Validation
- Full Raspberry Pi regression run: **752 tests passed, 15 skipped**.
- NBA and WNBA configuration and physical 64×32 display confirmed; NHL pregame records observed on the physical board.
- Changes merged into `main` via pull request #3 (merge commit `ab646bb`).
- Live NBA/WNBA headline delivery and complete in-game transition coverage remain follow-up checks.

## v0.2.0 (2026-10-16)

### Added
- NHL scoreboard integration, including classic and visual 64×32 layouts and favorite-team selection.
- Shared universal news rotation for MLB and NHL alongside administrator-defined RSS/Atom sources.
- Multi-sport display selection and rotation.

### Validation
- Raspberry Pi 3 production installation: **717 tests passed, 15 skipped**.
- MLB, NHL and news rotation verified on the physical matrix.
- Web and matrix system services verified after reboot.

## 0.1.0 preview (unreleased)

### Added
- Native 64×32 MLB Classic, matchup and previous-play screens with favorite-team configuration.
- Web configurator, board emulator, persistent authentication, color controls and Wi-Fi/hotspot recovery.
- Official MLB and configurable RSS/Atom news headlines.
- Clock with timezone dropdown and 12/24-hour formats.
- Open-Meteo and OpenWeatherMap weather adapters, daily forecast high/low, city/state labels and pixel-art icons.
- Shared clock, weather, news and game rotation, with exclusive display priority for live favorite-team games.
- Background weather caching, offline fallback and separately stored OpenWeatherMap credentials.
- Two-pixel safety margins on clock and weather screens.

### Validation
- Raspberry Pi developer reported 550 tests passing (15 skipped) after timezone UI changes.
- Integration review, release tag and deployment verification remain pending.

### Planned
- NBA, NFL, NHL, MLS and EFL modules.
- Further plugin ecosystem and release stabilization.

## Archived release-candidate verification notes (moved from README)

These notes preserve historical candidate observations; some statuses have since changed. Refer to newer entries above for current release acceptance.

## v0.6.0 English football release-candidate verification

- Branch: `feature/0.6.0-english-football`; **not yet merged, tagged or deployed to production**.
- Four divisions: Premier League, Championship, League One and League Two, with ESPN-backed fixtures, scores, club IDs, favorites, shared 64×32 layout and combined live-first rotation.
- English football is disabled by default. Goal enrichment polls ESPN match summaries **only for live fixtures** in the background; failures preserve scores and no network access occurs during frame rendering.
- Historical ESPN summary samples on October 17, 2026 yielded 11/11 stable goal IDs, 11/11 team IDs and match minutes, and 7/11 identified scorers. **Live ESPN goal delivery has not yet been verified**.
- Before production promotion, complete simulated lifecycle acceptance, a full regression run, a live-match observation, and Pi 3 upgrade/rollback health checks. See [v0.6.0 release checklist](docs/V060-RELEASE-CHECKLIST.md).

## v0.5.0 soccer release-candidate verification

- Branch: `feature/0.5.0-soccer`; not yet merged or tagged.
- Raspberry Pi 5 software updater: **1,018 tests, 15 skipped, no failures** (October 17, 2026), as reported from the device.
- MLS and NWSL share a compact 64×32 pixel layout with period/clock, stoppage-time, halftime, goal announcements, favorites, and live-game priority. The browser emulator has been visually reviewed.
- ESPN-style feed parsing and combined-league behavior have automated fixture coverage; real-time provider responses and goal transitions still require live observation.
- Final acceptance: check real MLS and NWSL feed responses and identifiers, both leagues enabled together, no-live supplemental rotation, service restart/health, and physical-matrix appearance where hardware is available. See [v0.5.0 release checklist](docs/V050-SOCCER-RELEASE-CHECKLIST.md).

## v0.4.5 release-candidate verification

- Feature branch: `feature/0.4.5-dashboard-polish`, not yet tagged or merged.
- Raspberry Pi 3: **857 tests passed, 15 skipped** (October 17, 2026), including isolated rollback and fresh-install regression coverage.
- Dashboard update, remote branch discovery, release-family filtering, matrix enable/disable, and rejection of an older unsafe branch confirmed on the Pi 3.
- Raspberry Pi 5: clean Raspberry Pi OS Trixie installation in emulator mode succeeded; board display remained operational after reboot.
- Automated rollback uses isolated command stubs; a real post-deployment failure and restoration have not been demonstrated.
- Remaining acceptance: clean physical-driver install, any outstanding Wi-Fi/operational checks, license review, and release decision.

## v0.4.0 NFL verification

Configure NFL under Sports & Rotation. Enable NFL headlines separately under Content & News. The NFL feed currently targets the local game day, so Sunday's matchups may not appear on Friday. NFL RSS parsing, configuration, and game rendering are covered by regression tests. Live NFL headlines and game transitions still require physical-matrix observation.

## v0.4.0 verification

- Raspberry Pi 3 on Raspberry Pi OS Trixie, 64×32 RGB LED matrix.
- Full regression suite: **780 tests, 15 skipped, no failures** (October 16, 2026).
- Both system services active, with the published framebuffer reported fresh by `ulsctl health`.
- NFL scheduled, live and final rendering, favorites, rotation and automatic news are covered by automated tests. Physical NFL live-game transitions and live RSS headline delivery remain follow-up observations.

## v0.3.0 verification

- Production Raspberry Pi 3 on Raspberry Pi OS Trixie, 64×32 RGB LED matrix.
- Full regression suite: **752 tests, 15 skipped, no failures** (October 16, 2026).
- `uls-web.service` and `uls-matrix.service` enabled and running automatically after reboot.
- Configurator responding on port 8080; physical MLB/NHL and universal news rotation verified previously, with NBA/WNBA display and configuration confirmed for v0.3.0.
- NHL pregame records are visible on the board; NBA/WNBA pregame records appear when available from the feed.
- NHL score feed retains last good data on transient errors and uses the configured timezone for the game-day date.
- NBA/WNBA news controls and RSS parsing are covered by tests; live headline delivery remains to be checked.

