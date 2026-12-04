"""Poll the installed update branch outside the frame publisher."""
from dataclasses import dataclass
import json
import subprocess
import threading
import time

from .display import Framebuffer


CHECK_INTERVAL = 6 * 60 * 60
RETRY_INTERVAL = 5 * 60
UPDATE_PIXEL = (160, 0, 0)


def check_update_status():
    result = subprocess.run(
        ['sudo', '-n', '/usr/local/libexec/uls-update-status'],
        capture_output=True, text=True, timeout=20, check=True,
    )
    return json.loads(result.stdout)


@dataclass(frozen=True)
class UpdateStatus:
    branch: str
    installed: str
    remote: str
    checked_at: float

    @property
    def available(self):
        return self.installed != self.remote


class UpdateIndicator:
    def __init__(self, *, check=check_update_status, clock=time.time):
        self._check = check
        self._clock = clock
        self.status = None

    def refresh(self):
        """Keep the last successful result if the next check fails."""
        try:
            result = self._check()
            branch, installed, remote = (result[key] for key in ('branch', 'installed', 'remote'))
            if not all(isinstance(value, str) and value for value in (branch, installed, remote)):
                raise ValueError('Malformed update status')
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return RETRY_INTERVAL
        self.status = UpdateStatus(branch, installed, remote, self._clock())
        return CHECK_INTERVAL

    def run(self, stop: threading.Event):
        # Allow the web service and initial frame publication to start first.
        if stop.wait(10):
            return
        while not stop.is_set():
            if stop.wait(self.refresh()):
                return

    def overlay(self, frame: Framebuffer) -> Framebuffer:
        status = self.status
        if status is None or not status.available or (frame.width, frame.height) != (64, 32):
            return frame
        decorated = Framebuffer(frame.width, frame.height)
        decorated.pixels = [row.copy() for row in frame.pixels]
        decorated.pixel(63, 31, UPDATE_PIXEL)
        return decorated
