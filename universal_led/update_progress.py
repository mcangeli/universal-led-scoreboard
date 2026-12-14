"""Read the root-owned updater's bounded status and log without changing either."""
from pathlib import Path
import subprocess

ROOT = Path("/var/lib/uls-update")
MAX_LOG_BYTES = 2 * 1024 * 1024
PENDING = frozenset({"scheduled", "running"})
STATES = PENDING | {"completed", "failed", "interrupted"}


def unit_state(*, run=subprocess.run):
    try:
        result = run(["systemctl", "show", "uls-dashboard-update.service",
                      "--property=LoadState", "--property=ActiveState"],
                     capture_output=True, text=True, timeout=2, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    properties = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if properties.get("LoadState") == "not-found":
        return "inactive"
    if result.returncode != 0:
        return None
    return properties.get("ActiveState")


def read_progress(root=ROOT, *, state_probe=unit_state):
    root = Path(root)
    try:
        with (root / "status").open("r", encoding="utf-8") as stream:
            state = stream.read(64).strip()
        if state not in STATES:
            state = "not started"
    except (OSError, UnicodeError):
        state = "not started"
    try:
        with (root / "latest.log").open("rb") as stream:
            log = stream.read(MAX_LOG_BYTES + 1)
        if len(log) > MAX_LOG_BYTES:
            log = log[:MAX_LOG_BYTES] + b"\n[Log exceeds 2 MiB; view complete file over SSH.]"
        log = log.decode("utf-8", errors="replace")
    except OSError:
        log = ""
    # A power cut, killed worker or other interrupted job can leave durable
    # 'running' behind. A definitive systemd observation, not a timeout,
    # distinguishes that from a live update. Never rewrite the root state.
    if state in PENDING and state_probe() in ("failed", "inactive"):
        # Re-read to avoid reporting an interruption if the worker completed
        # normally between the first status read and the systemd observation.
        try:
            latest = (root / "status").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            latest = state
        if latest in ("completed", "failed"):
            state = latest
        else:
            state = "interrupted"
            log += "\n[Update job is no longer active. Review the log and run Check for Updates before retrying.]"
    return {"status": state, "log": log}
