# Universal LED Scoreboard

- Run the complete regression suite with `python3 -m unittest discover -s tests -p 'test_*.py'`. Production uses Debian 13 and Python 3.13. Keep the 64×32 Raspberry Pi 3 target in mind.
- Keep the frame publisher free of network fetches. Use cached provider snapshots and deterministic clocks for rotation tests.
- Follow `docs/ROADMAP.md`; use a versioned candidate branch for development. Keep the changelog and relevant docs current. Wait for operator validation appropriate to the change before merging or tagging a stable release; preserve the existing 64×32 physical baseline.
- Every stable Core release must follow `docs/RELEASE-PROCESS.md`, including updating/testing/committing `mcangeli/uls-website` and deploying/verifying the live site or explicitly handing deployment off as pending. Never advertise a development candidate as stable.

- Treat local-first multi-board management as a standing design priority: LAN-only operation and management without a required hosted account, subscription, relay, centrally operated control service, or dedicated always-on manager. Preserve per-board autonomy, opt-in pairing and explicit authorization. Keep new profiles, settings, and authenticated APIs compatible with future local management; see `docs/ROADMAP.md`.
