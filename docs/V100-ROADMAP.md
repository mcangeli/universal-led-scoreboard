# Road to ULS v1.0 (historical)

This is the original pre-release planning record. ULS v1.0.0 shipped on 2026-12-14 and v1.1.1 followed on 2026-12-15. See the [current post-1.0 roadmap](ROADMAP.md) and [stable release process](RELEASE-PROCESS.md) for future work; consult the changelog for completed acceptance evidence.

Status: v0.11.0 released on 2026-12-14; v0.12.0 reliability and compatibility is in development. The goal is a dependable board that someone unfamiliar with ULS can install, configure, operate and maintain without developer assistance. Do not expand the sports list or change the display architecture just to reach 1.0.

## v0.11.0 — User experience
- Guided first-run setup: authenticated, resumable, skippable, and available voluntarily to existing boards. Use the existing Wi-Fi, time/weather, sport/favorites, matrix and reporting controls and their validation. Never change credentials, network settings, enable reporting or apply hardware changes simply by advancing the guide.
- Read-only system health view: local service state, matrix intent vs service state, published frame age, temperature, memory, storage, network link, cached provider status and rotation capacity. Download a strictly allowlisted diagnostic report without secrets, addresses, raw errors, logs, favorites, provider URLs or display contents.
- Improve catalog search, categories, previews and compatibility/update information. Preserve the existing plugin API v1 and settings across updates.
- Simplify the software update branch picker: stable main, installed branch, newest numerically versioned development branches, and an explicit advanced view of historical branches. Keep Git history and the existing fast-forward safety checks.
- Add brightness presets (form only, explicit save/apply) and a boot-local timed physical brightness override. Do not add a content override that bypasses live games or score-alert priority before 1.0.

## v0.12.0 — Reliability and compatibility
- Audit authentication, privileged helpers, credential isolation, trusted plugin execution, updater safety and backup/restore. Subprocesses are fault isolation, not a security sandbox.
- Test interrupted and failed updates, rollback, power cycling, offline startup and recovery, provider outages, stale caches, plugin failures and scheduler fairness.
- Test clean Trixie 64-bit installs on spare SD cards for Pi 3 and Pi 5. Publish an evidence-based support matrix; additional boards and matrix dimensions are optional.
- Review stable/development update channels and portable plugin configuration (no secrets or unreviewed execution).
- Consolidate installation, setup, troubleshooting and plugin-development docs. Keep the owner's private website deployment documentation in its separate private repository.

## v1.0.0-rc.1 — Feature freeze
- Run full automated and integration suites and validate upgrades and clean installs on the supported hardware.
- Seven-day continuous soak target on Pi 3 and Pi 5: monitor crashes/restarts, frame freshness, resource trends, provider recovery and idle/live priorities.
- Validate live sports on actual games. Verify motorsport timing during real sessions when possible; if still unverified, keep it optional and expressly experimental.
- Verify a new user can complete setup without developer intervention; check network recovery, brightness scheduling, plugin isolation, backup/restore and update failure recovery.
- Review source licensing, public documentation, privacy notice and opt-in reporting; do not infer physical device counts from voluntary statistics.

## v1.0.0 — General availability
- Publish supported hardware and stable upgrade guidance, stable screen-plugin API, complete user documentation and known limitations.
- Merge and tag only after release-candidate tests and operator validation. Keep the existing 64×32 target as the supported baseline.
- Future work after 1.0: additional display sizes, additional sports, multi-board fleet features, richer interactive demos. No feature here is a promise of support.

## Progress
- [x] Public project website and isolated virtual demo.
- [x] Optional installation reporting and v0.10.0 release.
- [x] v0.11.0 guided setup and health dashboard — automated validation and operator confirmation that both pages are available.
- [x] Cleaner branch picker — automated tests and operator validation.
- [x] Catalog search, categories, static previews and advisory compatibility/update status — implemented and automated tests passed. Individual on-device catalog actions remain to be checked during reliability qualification.
- [x] Brightness presets and temporary brightness override — automated tests and operator-confirmed physical override.
- [ ] v0.12.0 audit, failure testing, clean-install certification.
  - Updater job isolation, root-owned state and interruption visibility: initial candidate installed successfully on the development Pi; the next upgrade exercises the updated systemd worker. Failed-upgrade rollback and readiness now tested with isolated real Git repositories; hardware failure validation remains pending.
  - Internet outage and recovery: operator verified the development Pi continued operating with internet blocked and updated again when access returned. Simulated prolonged outage now expires stale team-sport scores and resumes idle content. Offline cold boot and Pi 3 physical validation remain pending.
  - Plugin scheduling faults: isolated and quarantined in deterministic tests; faulty-plugin hardware testing remains pending.
  - Installer resume: missing credentials and first-run progress, plus hotspot permission isolation covered in simulated installer tests; fresh-card installation still required.
  - Durable portable settings restore: automatic rollback after an interrupted process, tested with abrupt subprocess exits and interrupted recovery. Real Raspberry Pi restart/restore validation remains pending.
- [ ] [v1.0.0-rc.1 acceptance](V100-RC-CHECKLIST.md), hardware validation and extended soak.
