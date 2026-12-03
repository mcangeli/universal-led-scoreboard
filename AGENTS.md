# Universal LED Scoreboard

- Run the complete regression suite with `python3 -m unittest discover -s tests -p 'test_*.py'`. Production uses Debian 13 and Python 3.13. Keep the 64×32 Raspberry Pi 3 target in mind.
- Keep the frame publisher free of network fetches. Use cached provider snapshots and deterministic clocks for rotation tests.
- The v0.9.4 candidate branch is `feature/0.9.4-reliability-recovery`. Keep the changelog and relevant docs current. Wait for physical Pi 3 validation before merging or tagging this release.
