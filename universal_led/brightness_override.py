"""Short-lived, boot-local physical brightness requests.

The web service writes one bounded state file; the root matrix worker only
reads it. A monotonic deadline is unaffected by wall clock/timezone changes.
Nothing here changes matrix configuration, screen rotation or portable backups.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import stat
import tempfile
import time

PATH = Path("/run/uls/matrix-brightness-override.json")
MINUTES = (15, 30, 60, 120)
MAX_BYTES = 512


def read_override(path=PATH, *, now=None):
    """Ignore absent, expired, corrupt or non-regular files and use the schedule."""
    try:
        # The physical worker is privileged; never follow links or block on a FIFO.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_BYTES:
                return None
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return None
        now = time.monotonic() if now is None else now
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"brightness", "started", "expires"}:
            return None
        brightness, started, expires = data["brightness"], data["started"], data["expires"]
        if type(brightness) is not int or not 1 <= brightness <= 100:
            return None
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in (started, expires)):
            return None
        if not 0 <= started <= now < expires or not 0 < expires - started <= max(MINUTES)*60:
            return None
        return {"brightness": brightness, "remaining_seconds": math.ceil(expires - now)}
    except (OSError, ValueError, TypeError, OverflowError):
        return None


def set_override(request, path=PATH, *, now=None):
    path = Path(path)
    now = time.monotonic() if now is None else now
    if request == {"action": "cancel"}:
        path.unlink(missing_ok=True)
        return None
    if not isinstance(request, dict) or set(request) != {"action", "brightness", "minutes"} or request["action"] != "start":
        raise ValueError("Invalid brightness override request")
    brightness, minutes = request["brightness"], request["minutes"]
    if type(brightness) is not int or not 1 <= brightness <= 100:
        raise ValueError("Brightness must be an integer from 1 to 100")
    if type(minutes) is not int or minutes not in MINUTES:
        raise ValueError("Choose 15, 30, 60 or 120 minutes")
    # Never create /run/uls on a non-system install or change its ownership.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=path.parent, prefix=".brightness-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"brightness": brightness, "started": now, "expires": now + minutes*60}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return read_override(path, now=now)


def override_status(path=PATH, *, enabled):
    state = read_override(path)
    return {"active": state is not None, "matrix_enabled": enabled, "override": state}
