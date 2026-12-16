# ULS roadmap — after v1.1

Baseline: **v1.1.1** (2026-12-15). This is the planned development sequence, not a promise of release dates, hardware certification or provider access. Continue small maintenance releases as needed. The [changelog](../CHANGELOG.md) is the record of shipped features and validation evidence; the [historical 1.0 roadmap](V100-ROADMAP.md) and acceptance record retain their original context.

## v1.1.x — maintenance and reliability (ongoing)

- Close the outstanding seven-day soak, offline cold-boot/recovery, disposable-media failed-update/rollback, interrupted restore, plugin fault and rotation fairness checks on Pi 3/Pi 5. Never inject failures into a working production device.
- Record actual hardware, OS, driver, mode, commit and results. Pi Zero 2 W and Pi 4 remain unqualified targets; do not claim support beyond evidence. Fresh physical Pi 3 installation was accepted for v1.0.0; extended qualification remains open.
- Confirm live college football and other sport priorities, favorite-only alerts, finals-to-idle transitions, and season-aware standings. Actual live F1/NASCAR data remains experimental until verified during real sessions.

## v1.2.0 — resolution-independent rendering foundation (next development milestone)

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

- Investigate local discovery, naming/groups, central health and update controls, sharing profiles, and independent or synchronized content.
- Local-first and opt-in with explicit authentication and per-device authorization. No required cloud account or subscription; evaluate security and configuration migration before implementation.

## Release discipline

Follow the [stable release checklist](RELEASE-PROCESS.md) for every new stable release, including synchronizing the separate website repository and verifying public content after deployment. Keep version and capability claims evidence-based.
