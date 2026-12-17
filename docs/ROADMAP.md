# ULS roadmap — after v1.1

Baseline: **v1.1.1** (2026-12-15). This is the planned development sequence, not a promise of release dates, hardware certification or provider access. Continue small maintenance releases as needed. The [changelog](../CHANGELOG.md) is the record of shipped features and validation evidence; the [historical 1.0 roadmap](V100-ROADMAP.md) and acceptance record retain their original context.

## Standing priority — local-first multi-board management

Multi-board management is a product priority and a cross-release architectural requirement, not a cloud service roadmap. ULS should be usable, configurable, and manageable entirely on the owner's LAN. No ULS-hosted account, registration, relay, subscription, fleet-control backend or infrastructure operated by the project maintainer may be required. A board should continue running independently whenever other boards, the management UI or the Internet are unavailable. External live-data providers still require connectivity where applicable; optional installation reporting remains independent and off by default.

Design new display profiles, settings schemas, portable backups, device health/status and authenticated APIs so they can later be used by local multi-board management. Keep stable per-device identities local, avoid implicit trust between boards, and do not publish secrets, telemetry or local discovery information to a central service. Prefer a normal browser connected to an existing ULS board as the local management entry point, with manual IP/host entry as a fallback. No separate always-on management server should be required. The full fleet UI is planned for v1.6.0; foundational work and safe local prototypes may move earlier when they reduce later rework.

## v1.1.x — maintenance and reliability (ongoing)

- Close the outstanding seven-day soak, offline cold-boot/recovery, disposable-media failed-update/rollback, interrupted restore, plugin fault and rotation fairness checks on Pi 3/Pi 5. Never inject failures into a working production device.
- Record actual hardware, OS, driver, mode, commit and results. Pi Zero 2 W and Pi 4 remain unqualified targets; do not claim support beyond evidence. Fresh physical Pi 3 installation was accepted for v1.0.0; extended qualification remains open.
- Confirm live college football and other sport priorities, favorite-only alerts, finals-to-idle transitions, and season-aware standings. Actual live F1/NASCAR data remains experimental until verified during real sessions.

## v1.2.0 — resolution-independent rendering foundation (in development)

First candidate: [emulator and MLB color-preview pilot](RESPONSIVE-DISPLAY.md). This increment keeps physical geometry and the live scheduler unchanged; the remaining milestones below are not yet complete.

Use [MLB-LED-Scoreboard's resolution-specific coordinate approach](https://github.com/MLB-LED-Scoreboard/mlb-led-scoreboard/tree/master/coordinates) as an architectural reference, with original ULS layout templates, anchors/regions and measured fonts rather than duplicated rendering logic.

- Define a validated, bounded logical canvas size and shared layout context. Audit framebuffer creation, publisher/PPM bridge, matrix worker, browser preview, splash, setup screens, alerts, standings, and plugin runtime. Keep transport dimensions explicit end to end.
- Separate logical canvas from the physical panel rows/columns, chain length, parallel chains and mapping. Expose a multi-resolution emulator first; changing its dimensions must not reconfigure physical GPIO or restart an installed physical service.
- Preserve the existing 64×32 defaults, pixel output, saved settings, priority rules and fair rotation. Keep 64×32 as the physically supported baseline until other configurations are actually tested.
- Implement common anchors, text measurement, clipping/scroll bounds, layout regions and font selection; select resolution-specific templates when available. Prefer readable integer-pixel sizes and preserve aspect ratio. Unsupported dimensions must fail clearly or use an explicitly labeled safe fallback, never silently distort content.
- First emulator targets: 64×32, 128×32, 64×64 and 128×64. Other profiles (32×32, 192×64, chained panels) are later candidates, not promised support.
- Verify old native plugin API v1 remains compatible: a 64×32 frame can be centered/letterboxed or integer-scaled without stretching when space permits. Define a future opt-in resolution-aware plugin contract; do not require existing plugin authors to rewrite packages. Maintain the static 64×32 catalog-preview format independently of physical dimensions.
- Tests: default 64×32 golden frames/no visual regressions, configured dimensions and bounds, malformed settings and migration, emulator/physical isolation, existing plugins, unavailable/unsupported profiles, frame publication, live/alert override and idle fairness. Exercise every supported emulator profile with representative long labels, scores and animation. No network requests during rendering.
- Candidate branch and complete Core regression suite; operator confirmation on scorbrd-dev and existing physical 64×32 before merge/tag. Any additional physical configurations require a separate hardware acceptance record.

## v1.2.x — migrate existing content

- Apply shared layout primitives and native templates to each sport (live, pregame, final, standings and alerts), weather, clock, RSS, extra screens and plugins. Keep legacy fallback during migration.
- Add real native layouts that use extra information on wider/taller canvases rather than scaling alone. Update browser previews and public demo only for verified scenarios.
- Document resolution-aware plugin authoring and test tools. New sports should use the layout architecture, not add new fixed-coordinate rendering.

## v1.3.0 — display profiles and scheduling

- Named content profiles (Sports, Workday, Evening, Entertainment and custom), scheduled profile changes, quiet hours/sleep, temporary screen pinning and announcements, clearer rotation controls and theme choices.
- Preserve existing live-game/score-alert semantics; no implicit override. Existing explicitly opt-in scheduled plugin override remains distinct. Retain configuration and portable backup compatibility.

## v1.4.0 — sports expansion

- First candidates: NCAA men's and women's basketball. Then evaluate PGA, UEFA Champions League, World Cup, IndyCar, additional NASCAR series, tennis and minor-league baseball.
- Validate provider terms, data coverage and live behavior before claiming support. Keep sports opt-in and cached, and render across supported layout profiles.

## v1.5.0 — plugin ecosystem

- Developer template/SDK, emulator and automated manifest/catalog validation; improve configurable fields, reviewed updates and rollback.
- Independent plugin ideas and priorities are maintained in the [uls-plugins roadmap](https://github.com/mcangeli/uls-plugins/blob/main/ROADMAP.md). They may ship independently of Core when compatible; do not wait for v1.5 to publish a safe plugin.

## v1.6.0 — multi-board management

- Discover opted-in boards on the LAN (for example, mDNS) plus manual host/IP entry. Assign friendly names and groups; never auto-enroll discovered devices.
- Use an existing ULS dashboard as the management entry point. Pair explicitly per board, with revocable scoped authorization; do not assume LAN reachability grants access. Protect local device identities and credentials, prevent unauthorized configuration/updates, and keep network/hardware credentials device-specific.
- Show local connectivity, health, software version, current display and update status. Share compatible, non-secret content profiles; offer per-board or explicitly grouped changes with confirmation/results. Keep device-specific resolution, network and hardware settings intact.
- Provide independent schedules or optional synchronized content; loss of the manager, peers or WAN must not interrupt autonomous rendering, scheduling, or local configuration.
- No required cloud service, central account, subscription, public ingress, relay, or dedicated management server. Any future off-LAN access must be owner-controlled (for example, an existing VPN), optional and not hosted by ULS.
- Acceptance: two or more local boards remain manageable with WAN disconnected; unpaired devices cannot be controlled; settings/profile differences and mixed versions are handled safely; unreachable boards report clearly without blocking other boards. Validate local discovery plus manual pairing, credential revocation, independent operation on manager failure, and opt-in group actions before merge/tag.

## Release discipline

Follow the [stable release checklist](RELEASE-PROCESS.md) for every new stable release, including synchronizing the separate website repository and verifying public content after deployment. Keep version and capability claims evidence-based.
