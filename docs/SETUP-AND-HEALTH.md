# Setup guide and health diagnostics (v0.11 development)

## First-run setup
After a fresh supported system installation, sign in with the administrator password set during installation. The dashboard opens a six-step guided setup:
1. Wi-Fi or Ethernet
2. Timezone, clock and weather location
3. Sports and favorite teams
4. Physical matrix hardware, brightness and dimming
5. Optional installation reporting (off by default)
6. Health checks and board preview

Each step opens the established configuration page. Save changes there and use **Return to setup guide**, then Continue. Settings are not changed by moving forward, back, finishing or deferring the guide. Finish later saves progress and returns to Dashboard. Resume from Setup guide in the navigation. Existing installations are not prompted automatically; start the optional guide from that same navigation entry.

Progress is device-local, stored as an owner-only setup-guide.json, and excluded from portable configuration export. Reopening the guide does not reset settings or consent. New installation is the only automatic first-run trigger; an interrupted installer resume without a marker can use the manual entry. The setup guide does not verify internet access, physical panel wiring, or successful saving of individual settings; the operator reviews each step.

## Health & Diagnostics
Open **Health** in navigation. Refresh to collect a short-lived local snapshot, including:
- Web and matrix service states, saved matrix enabled flag, age of last published framebuffer.
- Available memory, free disk space, temperature, load and uptime when supported by the system.
- Wi-Fi/Ethernet link and recovery-profile state, and whether an IPv4 default route is present (not an internet connectivity test).
- Cached sport-feed state and time since successful refresh, news-worker status, rotation capacity and overdue counts, and aggregate plugin runtime health.

Unavailable values are explicitly shown when information cannot be obtained. A fresh file does not prove physical LEDs are working; check the physical board. Overdue content during live or override priority can be expected. Disabled feeds are shown as disabled.

**Download diagnostic report** saves the same allowlisted JSON locally. It excludes credentials, hostnames, network addresses, SSIDs, raw error strings/logs, provider URLs, team selections, plugin names, reporting identity and display contents. It does include software version, enabled-sport flags, aggregate counts and local resource metrics. Review the report before voluntarily sharing it. There is no automatic upload and no new provider network request.

## Validation
Use an existing board to verify that onboarding does not launch automatically and that manual start, back, defer/resume and finish persist without changing saved settings. Use a spare SD card or fresh emulator install to verify automatic first-run behavior. Review the health page on a physical Pi and an emulator. Confirm that network changes, reporting and matrix settings still require their separate explicit save/apply operations.
